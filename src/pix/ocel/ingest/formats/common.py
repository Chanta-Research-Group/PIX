"""Shared strict mapping from OCEL 2.0 records to the PIX model."""

from __future__ import annotations

import math
import re
from decimal import Decimal
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

from pix.ocel.build import BuildResult, build
from pix.ocel.ingest.contract import ImportPolicy, ImportStage, ImportStatus, Transformation
from pix.ocel.model import (
    E2O,
    O2O,
    Attribute,
    Event,
    EventAttr,
    EventType,
    Object,
    ObjectAttr,
    ObjectType,
    Value,
    ValueType,
)


class ValueEncoding(str, Enum):
    JSON = "json"
    XML = "xml"
    SQLITE = "sqlite"


class AdapterFailure(ValueError):
    """Expected source failure translated into an ImportResult issue."""

    def __init__(
        self,
        *,
        status: ImportStatus,
        stage: ImportStage,
        code: str,
        message: str,
        at: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.status = status
        self.stage = stage
        self.code = code
        self.at = at


def syntax_failure(
    code: str,
    message: str,
    at: tuple[str, ...] = (),
) -> AdapterFailure:
    return AdapterFailure(
        status=ImportStatus.SYNTAX_INVALID,
        stage=ImportStage.SYNTAX,
        code=code,
        message=message,
        at=at,
    )


def schema_failure(
    code: str,
    message: str,
    at: tuple[str, ...] = (),
) -> AdapterFailure:
    return AdapterFailure(
        status=ImportStatus.SCHEMA_INVALID,
        stage=ImportStage.SCHEMA,
        code=code,
        message=message,
        at=at,
    )


def mapping_failure(
    code: str,
    message: str,
    at: tuple[str, ...] = (),
) -> AdapterFailure:
    return AdapterFailure(
        status=ImportStatus.MAPPING_INVALID,
        stage=ImportStage.MAPPING,
        code=code,
        message=message,
        at=at,
    )


@dataclass(slots=True)
class _MappingContext:
    encoding: ValueEncoding
    policy: ImportPolicy = field(default_factory=ImportPolicy)
    timezone_normalization_count: int = 0
    legacy_timestamp_count: int = 0
    assumed_utc_count: int = 0
    string_coercion_count: int = 0
    merged_duplicate_attribute_count: int = 0


def map_document(
    document: object,
    *,
    encoding: ValueEncoding,
    policy: ImportPolicy | None = None,
) -> tuple[BuildResult, tuple[Transformation, ...]]:
    """Map one parsed OCEL 2.0 document without repair or record removal."""

    root = _require_mapping(document, ())
    _require_keys(
        root,
        required={"eventTypes", "objectTypes", "events", "objects"},
        allowed={"eventTypes", "objectTypes", "events", "objects"},
        at=(),
    )
    active_policy = policy if policy is not None else ImportPolicy()
    context = _MappingContext(encoding=encoding, policy=active_policy)

    event_types, event_schemas = _map_types(
        _require_list(root["eventTypes"], ("eventTypes",)),
        kind="event",
    )
    object_types, object_schemas = _map_types(
        _require_list(root["objectTypes"], ("objectTypes",)),
        kind="object",
    )
    events, e2o = _map_events(
        _require_list(root["events"], ("events",)),
        event_schemas,
        context,
    )
    objects, o2o = _map_objects(
        _require_list(root["objects"], ("objects",)),
        object_schemas,
        context,
    )

    try:
        result = build(
            event_types=event_types,
            object_types=object_types,
            events=events,
            objects=objects,
            e2o=e2o,
            o2o=o2o,
        )
    except OverflowError as exc:
        raise mapping_failure(
            "normalization_overflow",
            "Mapped values cannot be represented during canonical normalization.",
        ) from exc
    transformations: list[Transformation] = []
    if context.timezone_normalization_count:
        transformations.append(
            Transformation(
                code="timezone_to_utc",
                message=(
                    "Represented "
                    f"{context.timezone_normalization_count} timezone-aware "
                    "timestamp values in UTC without changing their instants."
                ),
                count=context.timezone_normalization_count,
            )
        )
    if context.legacy_timestamp_count:
        transformations.append(
            Transformation(
                code="legacy_timestamp_parsed",
                message=(
                    "Parsed "
                    f"{context.legacy_timestamp_count} legacy timestamp values "
                    "that contained explicit numeric UTC offsets."
                ),
                count=context.legacy_timestamp_count,
            )
        )
    if context.assumed_utc_count:
        transformations.append(
            Transformation(
                code="timezone_assumed_utc",
                message=(
                    "Assumed UTC for "
                    f"{context.assumed_utc_count} timestamp values that did not "
                    "contain timezone information."
                ),
                count=context.assumed_utc_count,
            )
        )
    if context.string_coercion_count:
        transformations.append(
            Transformation(
                code="string_value_from_nonstring",
                message=(
                    "Represented "
                    f"{context.string_coercion_count} declared string attribute "
                    "values from JSON or SQLite primitives using canonical text."
                ),
                count=context.string_coercion_count,
            )
        )
    if context.merged_duplicate_attribute_count:
        transformations.append(
            Transformation(
                code="merged_duplicate_object_attribute",
                message=(
                    "Merged "
                    f"{context.merged_duplicate_attribute_count} duplicate object "
                    "attribute assignments that shared name, value, and UTC instant."
                ),
                count=context.merged_duplicate_attribute_count,
            )
        )
    return result, tuple(transformations)


def _map_types(
    values: list[object],
    *,
    kind: str,
) -> tuple[
    tuple[EventType, ...] | tuple[ObjectType, ...],
    dict[str, dict[str, ValueType]],
]:
    declarations: list[EventType] | list[ObjectType] = []
    schemas: dict[str, dict[str, ValueType]] = {}
    root_name = f"{kind}Types"

    for index, raw in enumerate(values):
        at = (root_name, str(index))
        item = _require_mapping(raw, at)
        _require_keys(item, required={"name"}, allowed={"name", "attributes"}, at=at)
        name = _require_nonblank_text(item["name"], at + ("name",))
        raw_attributes = _require_list(item.get("attributes", []), at + ("attributes",))
        attributes: list[Attribute] = []
        schema: dict[str, ValueType] = {}
        for attr_index, raw_attribute in enumerate(raw_attributes):
            attr_at = at + ("attributes", str(attr_index))
            attribute = _require_mapping(raw_attribute, attr_at)
            _require_keys(
                attribute,
                required={"name", "type"},
                allowed={"name", "type"},
                at=attr_at,
            )
            attr_name = _require_nonblank_text(attribute["name"], attr_at + ("name",))
            if attr_name in schema:
                raise schema_failure(
                    "duplicate_attribute_declaration",
                    f"{kind.title()} type '{name}' declares attribute "
                    f"'{attr_name}' more than once.",
                    attr_at,
                )
            value_type = _map_value_type(attribute["type"], attr_at + ("type",))
            schema[attr_name] = value_type
            attributes.append(Attribute(attr_name, value_type))

        existing = schemas.get(name)
        if existing is not None and existing != schema:
            raise mapping_failure(
                "ambiguous_type_declaration",
                f"Duplicate {kind} type '{name}' has conflicting schemas.",
                at,
            )
        schemas.setdefault(name, schema)
        declaration = (
            EventType(name, tuple(attributes))
            if kind == "event"
            else ObjectType(name, tuple(attributes))
        )
        declarations.append(declaration)

    return tuple(declarations), schemas


def _map_events(
    values: list[object],
    schemas: dict[str, dict[str, ValueType]],
    context: _MappingContext,
) -> tuple[tuple[Event, ...], tuple[E2O, ...]]:
    events: list[Event] = []
    relations: list[E2O] = []
    for index, raw in enumerate(values):
        at = ("events", str(index))
        item = _require_mapping(raw, at)
        _require_keys(
            item,
            required={"id", "type", "time"},
            allowed={"id", "type", "time", "attributes", "relationships"},
            at=at,
        )
        event_id = _require_nonblank_text(item["id"], at + ("id",))
        event_type = _require_nonblank_text(item["type"], at + ("type",))
        event_time = _map_time(item["time"], at + ("time",), context)
        schema = schemas.get(event_type, {})
        attributes = _map_attributes(
            item.get("attributes", []),
            schema=schema,
            context=context,
            at=at + ("attributes",),
            object_attributes=False,
        )
        try:
            events.append(Event(event_id, event_type, event_time, attributes))
        except (TypeError, ValueError) as exc:
            raise mapping_failure(
                "invalid_event",
                f"Event '{event_id}' cannot be mapped: {exc}.",
                at,
            ) from exc

        raw_relations = _require_list(
            item.get("relationships", []), at + ("relationships",)
        )
        for relation_index, raw_relation in enumerate(raw_relations):
            rel_at = at + ("relationships", str(relation_index))
            relation = _require_mapping(raw_relation, rel_at)
            _require_keys(
                relation,
                required={"objectId", "qualifier"},
                allowed={"objectId", "qualifier"},
                at=rel_at,
            )
            object_id = _require_nonblank_text(
                relation["objectId"], rel_at + ("objectId",)
            )
            qualifier = _require_text(relation["qualifier"], rel_at + ("qualifier",))
            relations.append(E2O(event_id, object_id, qualifier))
    return tuple(events), tuple(relations)


def _map_objects(
    values: list[object],
    schemas: dict[str, dict[str, ValueType]],
    context: _MappingContext,
) -> tuple[tuple[Object, ...], tuple[O2O, ...]]:
    objects: list[Object] = []
    relations: list[O2O] = []
    for index, raw in enumerate(values):
        at = ("objects", str(index))
        item = _require_mapping(raw, at)
        _require_keys(
            item,
            required={"id", "type"},
            allowed={"id", "type", "attributes", "relationships"},
            at=at,
        )
        object_id = _require_nonblank_text(item["id"], at + ("id",))
        object_type = _require_nonblank_text(item["type"], at + ("type",))
        schema = schemas.get(object_type, {})
        attributes = _finalize_object_attributes(
            _map_attributes(
                item.get("attributes", []),
                schema=schema,
                context=context,
                at=at + ("attributes",),
                object_attributes=True,
            ),
            context=context,
            at=at + ("attributes",),
        )
        try:
            objects.append(Object(object_id, object_type, attributes))
        except (TypeError, ValueError) as exc:
            raise mapping_failure(
                "invalid_object",
                f"Object '{object_id}' cannot be mapped: {exc}.",
                at,
            ) from exc

        raw_relations = _require_list(
            item.get("relationships", []), at + ("relationships",)
        )
        for relation_index, raw_relation in enumerate(raw_relations):
            rel_at = at + ("relationships", str(relation_index))
            relation = _require_mapping(raw_relation, rel_at)
            _require_keys(
                relation,
                required={"objectId", "qualifier"},
                allowed={"objectId", "qualifier"},
                at=rel_at,
            )
            target = _require_nonblank_text(
                relation["objectId"], rel_at + ("objectId",)
            )
            qualifier = _require_text(relation["qualifier"], rel_at + ("qualifier",))
            relations.append(O2O(object_id, target, qualifier))
    return tuple(objects), tuple(relations)


def _map_attributes(
    raw: object,
    *,
    schema: dict[str, ValueType],
    context: _MappingContext,
    at: tuple[str, ...],
    object_attributes: bool,
) -> tuple[EventAttr, ...] | tuple[ObjectAttr, ...]:
    values = _require_list(raw, at)
    mapped: list[EventAttr] | list[ObjectAttr] = []
    for index, raw_attribute in enumerate(values):
        attr_at = at + (str(index),)
        attribute = _require_mapping(raw_attribute, attr_at)
        required = {"name", "value", "time"} if object_attributes else {"name", "value"}
        _require_keys(attribute, required=required, allowed=required, at=attr_at)
        name = _require_nonblank_text(attribute["name"], attr_at + ("name",))
        expected = schema.get(name)
        value = (
            _map_value(attribute["value"], expected, attr_at + ("value",), context)
            if expected is not None
            else _map_untyped_value(attribute["value"], attr_at + ("value",), context)
        )
        if object_attributes:
            time = _map_time(attribute["time"], attr_at + ("time",), context)
            mapped.append(ObjectAttr(name, value, time))
        else:
            mapped.append(EventAttr(name, value))
    return tuple(mapped)


def _map_value_type(value: object, at: tuple[str, ...]) -> ValueType:
    text = _require_text(value, at)
    try:
        return ValueType(text)
    except ValueError as exc:
        raise schema_failure(
            "unsupported_attribute_type",
            f"Unsupported OCEL attribute type '{text}'.",
            at,
        ) from exc


def _map_value(
    value: object,
    expected: ValueType,
    at: tuple[str, ...],
    context: _MappingContext,
) -> Value:
    if expected is ValueType.STRING:
        return _map_string_value(value, at, context)
    if expected is ValueType.TIME:
        return _map_time(value, at, context)
    if expected is ValueType.INTEGER:
        return _map_integer(value, at, context.encoding)
    if expected is ValueType.FLOAT:
        return _map_float(value, at, context.encoding)
    if expected is ValueType.BOOLEAN:
        return _map_boolean(value, at, context.encoding)
    raise RuntimeError(f"unhandled ValueType: {expected}")


def _map_untyped_value(
    value: object,
    at: tuple[str, ...],
    context: _MappingContext,
) -> Value:
    if context.encoding is ValueEncoding.XML:
        return _require_text(value, at)
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, str):
        return _require_text(value, at)
    raise mapping_failure(
        "unsupported_untyped_value",
        "Undeclared attributes must contain a primitive non-null value.",
        at,
    )


def _map_time(
    value: object,
    at: tuple[str, ...],
    context: _MappingContext,
) -> datetime:
    text = _require_text(value, at)
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    normalized = _normalize_iso_fractions(normalized, at)
    try:
        result = datetime.fromisoformat(normalized)
    except ValueError:
        result = _map_legacy_offset_time(text, at)
        context.legacy_timestamp_count += 1
    else:
        _require_microsecond_precision(text, at)
        # CPython discards a fractional offset when its integral part is zero.
        # Reconstruct explicit fractional offsets to preserve the actual instant.
        match = _FRACTIONAL_OFFSET.search(normalized)
        if match is not None and result.tzinfo is not None:
            offset = timedelta(
                hours=int(match["hour"]),
                minutes=int(match["minute"] or "0"),
                seconds=int(match["second"] or "0"),
                microseconds=int(match["fraction"][:6].ljust(6, "0")),
            )
            if match["sign"] == "-":
                offset = -offset
            result = result.replace(tzinfo=timezone(offset))
    if result.tzinfo is None or result.utcoffset() is None:
        result = result.replace(tzinfo=timezone.utc)
        context.assumed_utc_count += 1
    if result.utcoffset() != timedelta(0):
        context.timezone_normalization_count += 1
    try:
        return result.astimezone(timezone.utc)
    except OverflowError as exc:
        raise mapping_failure(
            "timestamp_out_of_range",
            "Timestamp falls outside the supported datetime range in UTC.",
            at,
        ) from exc


_FRACTIONAL_OFFSET = re.compile(
    r"(?P<sign>[+-])(?P<hour>[0-9]{2})"
    r"(?::?(?P<minute>[0-9]{2}))?(?::?(?P<second>[0-9]{2}))?"
    r"[.,](?P<fraction>[0-9]+)$"
)


_ISO_CLOCK = r"(?:[0-9]{2}:[0-9]{2}(?::[0-9]{2})?|[0-9]{2}(?:[0-9]{2}){0,2})"
_ISO_CALENDAR_DATE = r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{8})"
_ISO_CALENDAR_TIME = re.compile(
    rf"(?P<date>{_ISO_CALENDAR_DATE})(?P<separator>.)"
    rf"(?P<clock>{_ISO_CLOCK})(?:[.,](?P<clock_fraction>[0-9]+))?"
    rf"(?:(?P<sign>[+-])(?P<offset>{_ISO_CLOCK})"
    r"(?:[.,](?P<offset_fraction>[0-9]+))?)?",
    re.DOTALL,
)


def _normalize_iso_fractions(text: str, at: tuple[str, ...]) -> str:
    """Present exact clock/offset fractions consistently to Python 3.10+.

    Validate the complete calendar datetime shape before changing punctuation
    or width. CPython 3.10 accepts a narrower fractional syntax than 3.11.
    Calendar/time ranges remain datetime.fromisoformat's responsibility.
    """

    match = _ISO_CALENDAR_TIME.fullmatch(text)
    if match is None:
        if _LEGACY_OFFSET_TIME.fullmatch(text) is not None:
            return text
        raise mapping_failure(
            "invalid_timestamp",
            "Timestamp requires a calendar date and an explicit clock value.",
            at,
        )

    def clock_value(clock: str, fraction: str | None) -> str:
        parts = (
            clock.split(":")
            if ":" in clock
            else [clock[index : index + 2] for index in range(0, len(clock), 2)]
        )
        if int(parts[0]) >= 24 or any(int(part) >= 60 for part in parts[1:]):
            raise mapping_failure(
                "invalid_timestamp", "Timestamp clock or offset is out of range.", at
            )
        result = ":".join(parts + ["00"] * (3 - len(parts)))
        if fraction is not None:
            if len(parts) != 3:
                raise mapping_failure(
                    "invalid_timestamp",
                    "Fractional hours or minutes are unsupported; include seconds.",
                    at,
                )
            if any(digit != "0" for digit in fraction[6:]):
                raise mapping_failure(
                    "timestamp_precision_loss",
                    "Canonical V1 cannot preserve sub-microsecond timestamp precision.",
                    at,
                )
            result += "." + fraction[:6].ljust(6, "0")
        return result

    date = match["date"]
    if len(date) == 8:
        date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    result = (
        date + match["separator"] + clock_value(match["clock"], match["clock_fraction"])
    )
    if match["offset"] is not None:
        result += match["sign"] + clock_value(match["offset"], match["offset_fraction"])
    return result


def _require_microsecond_precision(text: str, at: tuple[str, ...]) -> None:
    """Check both the clock and UTC-offset fractions after successful ISO parsing."""

    for match in re.finditer(r"[.,]([0-9]+)", text):
        if any(digit != "0" for digit in match[1][6:]):
            raise mapping_failure(
                "timestamp_precision_loss",
                "Canonical V1 cannot preserve sub-microsecond timestamp precision.",
                at,
            )


_LEGACY_OFFSET_TIME = re.compile(
    r"^(?P<weekday>Mon|Tue|Wed|Thu|Fri|Sat|Sun) "
    r"(?P<month>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"(?P<day>\d{2}) (?P<year>\d{4}) "
    r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2}) "
    r"GMT(?P<sign>[+-])(?P<offset_hour>\d{2})(?P<offset_minute>\d{2})"
    r"(?: \(.+\))?$"
)
_MONTHS = {
    name: index
    for index, name in enumerate(
        (
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ),
        start=1,
    )
}
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _map_legacy_offset_time(text: str, at: tuple[str, ...]) -> datetime:
    match = _LEGACY_OFFSET_TIME.match(text)
    if match is None:
        raise mapping_failure(
            "invalid_timestamp",
            f"Timestamp '{text}' is not a supported date-time value.",
            at,
        )
    groups = match.groupdict()
    if int(groups["offset_hour"]) >= 24 or int(groups["offset_minute"]) >= 60:
        raise mapping_failure(
            "invalid_timestamp", "Legacy timestamp offset is out of range.", at
        )
    direction = 1 if groups["sign"] == "+" else -1
    try:
        offset = timezone(
            direction
            * timedelta(
                hours=int(groups["offset_hour"]),
                minutes=int(groups["offset_minute"]),
            )
        )
        result = datetime(
            int(groups["year"]),
            _MONTHS[groups["month"]],
            int(groups["day"]),
            int(groups["hour"]),
            int(groups["minute"]),
            int(groups["second"]),
            tzinfo=offset,
        )
    except ValueError as exc:
        raise mapping_failure(
            "invalid_timestamp",
            f"Timestamp '{text}' contains an invalid date or offset.",
            at,
        ) from exc
    if _WEEKDAYS[result.weekday()] != groups["weekday"]:
        raise mapping_failure(
            "invalid_timestamp_weekday",
            f"Timestamp '{text}' contains a mismatched weekday.",
            at,
        )
    return result


_INTEGER = re.compile(r"^[+-]?\d+$")


def _map_integer(
    value: object,
    at: tuple[str, ...],
    encoding: ValueEncoding,
) -> int:
    if isinstance(value, bool):
        raise mapping_failure("integer_required", "Expected an integer value.", at)
    if isinstance(value, int):
        return value
    if (
        encoding is not ValueEncoding.JSON
        and isinstance(value, str)
        and _INTEGER.match(value)
    ):
        try:
            return int(value)
        except ValueError as exc:
            raise mapping_failure(
                "integer_out_of_range",
                "Integer exceeds the supported interpreter conversion limit.",
                at,
            ) from exc
    raise mapping_failure("integer_required", "Expected an integer value.", at)


def _map_float(
    value: object,
    at: tuple[str, ...],
    encoding: ValueEncoding,
) -> float:
    if isinstance(value, bool):
        raise mapping_failure("float_required", "Expected a finite float value.", at)
    if isinstance(value, (int, float)):
        try:
            result = float(value)
        except OverflowError as exc:
            raise mapping_failure(
                "float_out_of_range", "Value cannot be represented as a float.", at
            ) from exc
    elif encoding is not ValueEncoding.JSON and isinstance(value, str):
        try:
            result = float(value)
        except ValueError as exc:
            raise mapping_failure(
                "float_required", "Expected a finite float value.", at
            ) from exc
    else:
        raise mapping_failure("float_required", "Expected a finite float value.", at)
    if not math.isfinite(result):
        raise mapping_failure("float_required", "Expected a finite float value.", at)
    return result


def _finalize_object_attributes(
    attributes: tuple[ObjectAttr, ...],
    *,
    context: _MappingContext,
    at: tuple[str, ...],
) -> tuple[ObjectAttr, ...]:
    """Drop duplicate object assignments with the same name, instant, and value."""

    if not attributes:
        return attributes
    kept: list[ObjectAttr] = []
    seen: set[tuple[str, datetime, Value]] = set()
    merged = 0
    for attribute in attributes:
        instant = attribute.time.astimezone(timezone.utc)
        key = (attribute.name, instant, attribute.value)
        if key in seen:
            if context.policy.strict:
                raise mapping_failure(
                    "duplicate_object_attribute_assignment",
                    (
                        f"Object attribute '{attribute.name}' repeats at the same "
                        "UTC instant with the same value."
                    ),
                    at,
                )
            merged += 1
            continue
        seen.add(key)
        kept.append(attribute)
    context.merged_duplicate_attribute_count += merged
    return tuple(kept)


def _declared_string_from_primitive(value: object) -> str:
    """Render JSON/SQLite primitives as deterministic declared-string text.

    Integers use decimal notation. Finite floats use the shortest IEEE-754
    ``repr``, expanded losslessly through ``Decimal`` into plain fixed-point text
    without an exponent; trailing fractional zeros are stripped while integral
    floats keep a ``.0`` suffix. Booleans use JSON literals ``true`` and
    ``false``. Non-finite floats cannot be coerced.
    """

    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return f"{value:d}"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TypeError("non-finite float cannot be coerced to declared string")
        if value == 0.0:
            return "-0.0" if math.copysign(1.0, value) < 0 else "0.0"
        plain = format(Decimal(repr(value)), "f")
        sign = "-" if plain.startswith("-") else ""
        body = plain[1:] if sign else plain
        if "." in body:
            integer_part, fraction = body.split(".", 1)
            fraction = fraction.rstrip("0")
            body = f"{integer_part}.0" if not fraction else f"{integer_part}.{fraction}"
        else:
            body = f"{body}.0"
        return f"{sign}{body}"
    raise TypeError("unsupported primitive for declared-string coercion")


def _map_string_value(
    value: object,
    at: tuple[str, ...],
    context: _MappingContext,
) -> str:
    if isinstance(value, str):
        return _require_text(value, at)
    if context.encoding in (ValueEncoding.JSON, ValueEncoding.SQLITE):
        if context.policy.strict:
            raise mapping_failure(
                "string_required",
                "Declared string attributes require textual values in strict mode.",
                at,
            )
        if isinstance(value, (bool, int, float)):
            context.string_coercion_count += 1
            try:
                return _declared_string_from_primitive(value)
            except TypeError as exc:
                if "non-finite float" in str(exc):
                    raise mapping_failure(
                        "nonfinite_declared_string_value",
                        "Declared string attributes cannot use non-finite numbers.",
                        at,
                    ) from exc
                raise mapping_failure(
                    "string_required",
                    "Expected a string value.",
                    at,
                ) from exc
    raise mapping_failure("string_required", "Expected a string value.", at)


def _map_boolean(
    value: object,
    at: tuple[str, ...],
    encoding: ValueEncoding,
) -> bool:
    if isinstance(value, bool):
        return value
    if encoding is not ValueEncoding.JSON:
        if value in (1, "1", "true"):
            return True
        if value in (0, "0", "false"):
            return False
    raise mapping_failure("boolean_required", "Expected a boolean value.", at)


def _require_mapping(value: object, at: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise schema_failure("object_required", "Expected a JSON-style object.", at)
    return value


def _require_list(value: object, at: tuple[str, ...]) -> list[object]:
    if not isinstance(value, list):
        raise schema_failure("array_required", "Expected an array.", at)
    return value


def _require_text(value: object, at: tuple[str, ...]) -> str:
    if not isinstance(value, str):
        raise mapping_failure("string_required", "Expected a string value.", at)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise mapping_failure(
            "invalid_unicode", "Text contains an unpaired Unicode surrogate.", at
        ) from exc
    return value


def _require_nonblank_text(value: object, at: tuple[str, ...]) -> str:
    text = _require_text(value, at)
    if not text.strip():
        raise mapping_failure(
            "nonblank_string_required",
            "Expected a nonblank string.",
            at,
        )
    return text


def _require_keys(
    value: dict[str, Any],
    *,
    required: set[str],
    allowed: set[str],
    at: tuple[str, ...],
) -> None:
    missing = sorted(required.difference(value))
    if missing:
        raise schema_failure(
            "missing_required_member",
            f"Missing required member(s): {', '.join(missing)}.",
            at,
        )
    unexpected = sorted(set(value).difference(allowed))
    if unexpected:
        raise schema_failure(
            "unexpected_member",
            f"Unexpected member(s): {', '.join(unexpected)}.",
            at,
        )


__all__ = [
    "AdapterFailure",
    "ValueEncoding",
    "map_document",
    "mapping_failure",
    "schema_failure",
    "syntax_failure",
]
