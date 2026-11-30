# Reading and Inspecting OCEL 2.0 Logs

This guide applies to PIX `0.2.0`.

## Supported inputs

PIX reads OCEL 2.0 JSON, XML, and SQLite files without PM4Py, OCPA, pandas, or
another runtime dependency.

Common recognized names include:

- JSON: `.json`, `.jsonocel`, `.json.gz`, `.jsonocel.gz`
- XML: `.xml`, `.xmlocel`, `.xml.gz`, `.xmlocel.gz`
- SQLite: `.sqlite`, `.sqlite3`, `.db`

When the filename is not informative, PIX can detect uncompressed JSON, XML,
and SQLite content from its leading bytes.

## Read a valid OCEL

Use `read_ocel()` for the normal path-based workflow:

```python
from pix.ocel import read_ocel

log = read_ocel("order-management.json")

print(log.summary())
print(log.describe())
```

`read_ocel()` returns an immutable canonical `OCEL`. If the source cannot
produce a valid OCEL, it raises `OCELImportError` instead of returning a
partially valid object.

## Inspect the dataset

The returned object exposes deterministic information suitable for terminal
output, application code, and AI tools:

```python
print(log.info())
print(log.describe())

event = log.get_event("e1")
obj = log.get_object("o1")

create_events = log.events_by_type("create order")
orders = log.objects_by_type("order")

event_relations = log.e2o_for_event("e1")
event_objects = log.objects_for_event("e1")
object_events = log.events_for_object("o1")

outgoing = log.outgoing_o2o("o1")
incoming = log.incoming_o2o("o1")
```

Qualifier filters are optional and preserve qualified relation evidence:

```python
targets = log.objects_for_event("e1", qualifier="target")
audit_relations = log.e2o_for_event("e1", qualifier="audit")
```

PIX does not collapse two relations merely because they have the same event
and object endpoints but different qualifiers.

## Timestamp behavior

Canonical PIX timestamps are timezone-aware and represented in UTC. The
default reader applies these rules without requiring extra parameters:

1. ISO 8601 timestamps with `Z` remain UTC.
2. Timestamps with numeric offsets retain their instants and are represented in
   UTC.
3. Supported legacy timestamps containing an explicit numeric `GMT` offset are
   parsed and represented in UTC.
4. When timezone information is absent, PIX assumes UTC and records a warning.

Inspect the result directly:

```python
print(log.timezone_type)               # "UTC"
print(log.timezone_info.source_type)   # e.g. "OFFSET_AWARE"
print(log.timezone_info.to_dict())
print(log.warnings)
print(log.import_info.to_dict())
```

Possible `source_type` values are:

- `UTC`
- `OFFSET_AWARE`
- `LEGACY_OFFSET_AWARE`
- `ASSUMED_UTC`
- `MIXED_WITH_ASSUMED_UTC`

When timezone-free values are encountered, `read_ocel()` emits one aggregated
`TimezoneAssumptionWarning`. The warning count remains available through
`log.timezone_info.assumed_utc_count` and `log.warnings`.

The import metadata is evidence about reading the source. It does not change
OCEL equality or the Canonical V1 digest. If authoritative source timezone
metadata later becomes available, re-import logs that used an assumed timezone.

## Diagnose an invalid source

Use `import_ocel()` when an application needs structured evidence rather than
an exception-only workflow:

```python
from pix.ocel import import_ocel

result = import_ocel("source.sqlite")

print(result.status)
print(result.summary())
print(result.describe())

if result.valid:
    log = result.require_ocel()
else:
    for issue in result.import_issues:
        print(issue.stage, issue.code, issue.message, issue.at)

    if result.semantic_report is not None:
        for issue in result.semantic_report.issues:
            print(issue.code, issue.message, issue.at)
```

Import failures are separated into these terminal statuses:

- `unavailable`
- `unsupported`
- `syntax_invalid`
- `schema_invalid`
- `mapping_invalid`
- `semantic_invalid`
- `valid`

A semantic-invalid result retains the mapped candidate and semantic report. A
failure before semantic mapping does not fabricate a candidate.

## Handle `OCELImportError`

`OCELImportError` carries the same `ImportResult` used by `import_ocel()`:

```python
from pix.ocel import OCELImportError, read_ocel

try:
    log = read_ocel("source.json")
except OCELImportError as error:
    print(error.result.status)
    print(error.result.describe())
```

## Source and canonical identity

For valid imports, `ImportResult` records both the source-file identity and the
canonical dataset identity:

```python
result = import_ocel("source.xml")

print(result.source_sha256)
print(result.source_size)

if result.canonical_digest is not None:
    print(result.canonical_digest.identifier)
```

Different JSON, XML, and SQLite files may have different source hashes while
producing the same canonical digest when they represent the same OCEL.

## Standard OCEL 2.0 log compatibility

`import_ocel(..., strict=False)` (the default) applies an evidence-preserving
compatibility policy for the official OCEL 2.0 logs on ocel-standard.org. Every
conversion is recorded in `ImportResult.transformations` and surfaced as profile
warnings on `ImportResult.import_issues`. Nothing is applied silently.

### Timestamp assumptions (PIX, not required by OCEL 2.0)

OCEL 2.0 and ISO 8601 allow timestamps without an explicit timezone. **PIX assumes
UTC** for any timestamp that lacks timezone information (`timezone_assumed_utc`).
This assumption is disclosed in the import result and on the resulting OCEL via
`OCELImportInfo` / `ImportIssue`. It is **not** controlled by `strict=True`: even
strict import records the assumption, and `read_ocel` may still emit
`TimezoneAssumptionWarning`. Admission that rejects assumed UTC is separate:
`ImportResult.require_ocel(reject_timezone_assumptions=True)`.

### Declared-string coercion from JSON/SQLite primitives

When the declared OCEL type is `string` but the JSON literal or SQLite cell is a
primitive, PIX coerces using a lossless fixed rule:

| source value | stored string |
| --- | --- |
| integer `42` | `"42"` |
| float `1.0` | `"1.0"` |
| float `0.00001` | `"0.00001"` |
| float `0.30000000000000004` | `"0.30000000000000004"` |
| float `1e-20` | `"0.00000000000000000001"` |
| float `1e9` | `"1000000000.0"` |
| boolean `true` | `"true"` |
| boolean `false` | `"false"` |

Integers use decimal notation. Finite floats take Python's shortest `repr`, expand
it exactly with `decimal.Decimal`, and render plain fixed-point text without an
exponent; trailing fractional zeros are stripped, while integral floats keep a `.0`
suffix (for example `1e9` → `"1000000000.0"`). Non-finite JSON numbers are already
rejected at parse time; non-finite SQLite REAL cells fail with
`nonfinite_declared_string_value`. Booleans use lowercase JSON literals. Two
different IEEE-754 floats always produce different strings under this rule. XML
text that already matches the stored string shares the same canonical digest.

### SQLite repairs (OCEL 2.0 §3 initial value, §6 object tables)

- **Attribute-less object tables** (`ocel_id` only, OCEL 2.0 §6): accepted with
  `sqlite_attributeless_object_table` when not `strict=True`.
- **`NULL` `ocel_time` on object attribute rows** (OCEL 2.0 §3 initial / time-0):
  represented at `1970-01-01T00:00:00Z` with `sqlite_null_object_attribute_time`.
  This applies to the base row and to any change row whose `ocel_time` is `NULL`,
  including rows between other timed changes. Assigning those rows to the initial
  instant can change the chronological order of an object's attribute history
  relative to the raw SQLite row order.
- Two assignments for the same object attribute at the same UTC instant with
  **different** values remain rejected (including two rows both mapped to the
  epoch via `NULL` or explicit `1970-01-01T00:00:00Z`).

### Duplicate object attributes

Duplicate assignments with the same name, value, and UTC instant but different
timezone notation in the source text are merged (`merged_duplicate_object_attribute`).
Differing values at the same instant are still rejected.

### `strict=True` scope

`import_ocel(..., strict=True)` rejects:

- declared-string coercion from non-text JSON/SQLite primitives (`string_required`);
- merged duplicate object attributes (`duplicate_object_attribute_assignment`);
- attribute-less SQLite object tables missing `ocel_time` / `ocel_changed_field`;
- `NULL` SQLite `ocel_time` on object attribute rows.

`strict=True` does **not** reject: timezone-free timestamps (UTC assumption),
offset normalization, legacy timestamp parsing, or optional
`sqlite_attribute_types_as_string` (off by default).

### SQLite logical types for official logs

By default, SQLite import keeps physical SQL column types (INTEGER, REAL, TIME,
and so on) as in v0.5.1. For Zenodo standard logs, pass
`import_ocel(..., sqlite_attribute_types_as_string=True)` so INTEGER/REAL/TIME
columns are declared as OCEL `string` and cell values use the coercion table
above.

`tools/check_ocel_standard_logs.py` and the scheduled CI workflow enable that
opt-in flag. They verify cross-format digest equality under logical string typing,
not default physical SQLite typing (default-mode SQLite digests are intentionally
not compared there).

Verify the nine official Logistics, Order Management, and Procure-to-Pay files
with `python tools/check_ocel_standard_logs.py`.

## Current compatibility boundary

Beyond the standard-log profile above, PIX does not silently remove dangling
relations, synthesize missing objects, or discard invalid records.

Passing schema validation alone does not establish semantic validity. Use the
`ImportResult` and its semantic report when onboarding a new producer or export
tool.
