#!/usr/bin/env python3
"""Download and verify the nine official OCEL 2.0 standard logs.

Imports with ``sqlite_attribute_types_as_string=True`` (default here) to assert
cross-format digest parity. Default physical SQLite imports remain valid but are
not compared across formats in this tool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from pix.ocel import import_ocel

_LOGS: tuple[tuple[str, int, str], ...] = (
    ("logistics.json", 24330967, "73701f46b27a315ecd8bc79f039ca261b20960800077496fae527f3e1aaadf5e"),
    ("logistics.sqlite", 24330967, "9fde96e7c847172bb468c280d520664ec396f9a654dcb9840b58d962677e647f"),
    ("logistics.xml", 24330967, "ebb38c5b5afe1e3f77a2fa65f5641b76be052e14fc91de4ba18f89ec07c50634"),
    ("order_management.json", 18376622, "8361c57f6ad55192dbe572ac345daa13fd9bba0edf1584f36a0c69eca882f9c9"),
    ("order_management.sqlite", 18376622, "45baa572906fd7b9bad535bb0b4c5c173f37f8f9a8471863bc14060839e2e1c7"),
    ("order_management.xml", 18376622, "6041158601c29bde9b2b2021039ee12938d2479a4d33c2a9e5716519dae83120"),
    ("procure_to_pay.json", 24331871, "cc0ffb008d6d0c67cccf17881a024838466253131fd1c253532d050d9560feeb"),
    ("procure_to_pay.sqlite", 24331871, "b75d29e9cb4c897ca89a9744a0dd992e9b95bff2e04e44a9fee790785c32d4d5"),
    ("procure_to_pay.xml", 24331871, "4e92c277b97e1e58ea528589faef286e210e2ddb7a95507b67da14426bdb5e2a"),
)
_FORMATS_PER_LOG = frozenset({"json", "sqlite", "xml"})


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(record_id: int, name: str, destination: Path) -> None:
    url = f"https://zenodo.org/api/records/{record_id}/files/{name}/content"
    with urllib.request.urlopen(url) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)


def _load_or_fetch(
    name: str,
    record_id: int,
    expected_sha256: str,
    cache: Path,
    *,
    refresh: bool,
) -> Path:
    path = cache / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or refresh:
        print(f"download {name}")
        _download(record_id, name, path)
    actual = _sha256(path)
    if actual != expected_sha256:
        print(
            f"hash mismatch for {name}: expected {expected_sha256}, got {actual}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return path


def _import_rows(
    cache: Path,
    *,
    refresh: bool,
    sqlite_attribute_types_as_string: bool,
) -> tuple[list[dict[str, object]], dict[str, dict[str, str | None]], bool]:
    rows: list[dict[str, object]] = []
    by_log: dict[str, dict[str, str | None]] = {}
    digest_match = True

    for name, record_id, expected_sha256 in _LOGS:
        path = _load_or_fetch(
            name, record_id, expected_sha256, cache, refresh=refresh
        )
        suffix = name.rsplit(".", 1)[-1]
        result = import_ocel(
            path,
            sqlite_attribute_types_as_string=sqlite_attribute_types_as_string,
        )
        log_name = name.rsplit(".", 1)[0]
        digest = (
            result.canonical_digest.identifier.split(":")[-1]
            if result.canonical_digest is not None
            else None
        )
        warnings = sum(
            1 for issue in result.import_issues if issue.level.value == "warning"
        )
        by_log.setdefault(log_name, {})[suffix] = digest
        rows.append(
            {
                "file": name,
                "status": result.status.value,
                "warnings": warnings,
                "conversionRecords": len(result.transformations),
                "digest": digest,
            }
        )

    for log_name, digests in by_log.items():
        if set(digests) != _FORMATS_PER_LOG:
            digest_match = False
            continue
        values = tuple(digests[fmt] for fmt in sorted(_FORMATS_PER_LOG))
        if any(value is None for value in values) or len(set(values)) != 1:
            digest_match = False

    return rows, by_log, digest_match


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(".cache/ocel-standard-logs"),
        help="Directory for downloaded logs (not committed).",
    )
    parser.add_argument("--refresh", action="store_true", help="Re-download all files.")
    parser.add_argument(
        "--sqlite-attribute-types-as-string",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Enable SQLite logical string typing for cross-format parity "
            "(default: enabled)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print results as JSON instead of a table.",
    )
    args = parser.parse_args(argv)

    rows, by_log, digest_match = _import_rows(
        args.cache,
        refresh=args.refresh,
        sqlite_attribute_types_as_string=args.sqlite_attribute_types_as_string,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "sqliteAttributeTypesAsString": (
                        args.sqlite_attribute_types_as_string
                    ),
                    "rows": rows,
                    "digestMatchByLog": by_log,
                    "allLogsMatch": digest_match,
                },
                indent=2,
            )
        )
    else:
        mode = (
            "sqlite_logical_string=on"
            if args.sqlite_attribute_types_as_string
            else "sqlite_logical_string=off"
        )
        print(f"mode: {mode}")
        print("file\tstatus\twarnings\tconversion_records\tdigest")
        for row in rows:
            print(
                f"{row['file']}\t{row['status']}\t{row['warnings']}\t"
                f"{row['conversionRecords']}\t{row['digest']}"
            )
        print(f"per_log_digest_match: {'yes' if digest_match else 'no'}")

    if any(row["status"] != "valid" for row in rows):
        return 1
    if not digest_match:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())