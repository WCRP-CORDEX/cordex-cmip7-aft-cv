"""Plan or apply esgvoc collection updates from the conventional main branch."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = {
    "activity_id": "activity",
    "domain_id": "region",
    "driving_experiment_id": "experiment",
    "driving_institution_id": "organisation",
    "driving_source_id": "source",
    "frequency": "frequency",
    "institution_id": "organisation",
    "source_id": "source",
    "source_type": "source_type",
}
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def load_main_collection(ref: str, collection: str) -> dict[str, Any]:
    path = f"CORDEX-CMIP7-AFT_{collection}.json"
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{ref}:{path}: invalid JSON at line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(payload, dict) or collection not in payload:
        raise ValueError(f"{ref}:{path} must contain a {collection} object")
    entries = payload[collection]
    if not isinstance(entries, dict) or not entries:
        raise ValueError(f"{ref}:{path} must contain a non-empty {collection} object")
    return entries


def resolve_term(name: str, terms: list[Any], descriptor: str) -> Any:
    exact = [term for term in terms if getattr(term, "drs_name", None) == name]
    matches = exact or [
        term
        for term in terms
        if isinstance(getattr(term, "drs_name", None), str)
        and term.drs_name.casefold() == name.casefold()
    ]
    if len(matches) != 1:
        raise ValueError(
            f"{descriptor} {name!r}: expected one universe match, found {len(matches)}"
        )
    return matches[0]


def project_fields(collection: str, value: Any) -> dict[str, Any]:
    if collection in {"institution_id", "driving_experiment_id"}:
        field = "institution" if collection == "institution_id" else "experiment"
        if not isinstance(value, str) or not value:
            raise ValueError(f"{collection} requires a non-empty description")
        return {field: value}
    if collection in {"domain_id", "driving_source_id", "source_id"}:
        if not isinstance(value, dict):
            raise ValueError(f"{collection} entry must be an object")
        if collection == "source_id":
            label = value.get("label_extended")
            year = value.get("release_year")
            if not isinstance(label, str) or not label or not isinstance(year, str) or not year:
                raise ValueError("source_id requires label_extended and release_year")
            return {"source": [f"{label} ({year})", label]}
        source_field = "domain" if collection == "domain_id" else "driving_source"
        output_field = "description" if collection == "domain_id" else source_field
        description = value.get(source_field)
        if not isinstance(description, str) or not description:
            raise ValueError(f"{collection} requires a non-empty {source_field}")
        return {output_field: description}
    return {}


def plan_collection(
    root: Path,
    collection: str,
    entries: dict[str, Any],
    terms: list[Any],
) -> tuple[dict[Path, dict[str, Any]], list[Path], list[str]]:
    descriptor = COLLECTIONS[collection]
    directory = root / collection
    if not (directory / "000_context.jsonld").is_file():
        raise ValueError(f"Missing collection context: {directory}")
    planned: dict[Path, dict[str, Any]] = {}
    errors: list[str] = []
    expected: set[Path] = set()

    for name, value in sorted(entries.items()):
        try:
            term = resolve_term(name, terms, descriptor)
            identifier = term.id
            if not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier):
                raise ValueError(f"Invalid universe identifier {identifier!r}")
            path = directory / f"{identifier}.json"
            if path in expected:
                raise ValueError(f"Multiple {collection} entries resolve to {identifier!r}")
            expected.add(path)
            identity = {"@context": "000_context.jsonld", "id": identifier, "type": descriptor}
            existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(existing, dict):
                raise ValueError(f"{path} must contain a JSON object")
            for key, expected_value in identity.items():
                if key in existing and existing[key] != expected_value:
                    raise ValueError(f"{path}: conflicting {key}: {existing[key]!r}")
            payload = {**existing, **identity, **project_fields(collection, value)}
            if payload != existing:
                planned[path] = payload
        except ValueError as exc:
            errors.append(f"{collection}/{name}: {exc}")

    stale = sorted(set(directory.glob("*.json")) - expected)
    return planned, stale, errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="main", help="Local Git ref to read (default: main)")
    parser.add_argument(
        "--collection", choices=COLLECTIONS, action="append",
        help="Collection to synchronize; repeat to select multiple collections",
    )
    parser.add_argument("--write", action="store_true", help="Apply additions and updates")
    args = parser.parse_args()

    import esgvoc.api as ev

    ref = subprocess.run(
        ["git", "rev-parse", "--verify", f"{args.ref}^{{commit}}"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.strip()
    print(f"Reading {args.ref} at {ref}")
    descriptors: dict[str, list[Any]] = {}
    changes: dict[Path, dict[str, Any]] = {}
    errors: list[str] = []
    for collection in args.collection or COLLECTIONS:
        if collection == "driving_source_id":
            errors.append(
                "driving_source_id: synchronization is blocked because CMIP7 models "
                "and ERA5 use different universe descriptors; the collection "
                "representation must be resolved first"
            )
            continue
        descriptor = COLLECTIONS[collection]
        if descriptor not in descriptors:
            descriptors[descriptor] = ev.get_all_terms_in_data_descriptor(descriptor)
            if not descriptors[descriptor]:
                raise ValueError(f"Universe descriptor {descriptor!r} has no terms")
        try:
            entries = load_main_collection(ref, collection)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        planned, stale, issues = plan_collection(ROOT, collection, entries, descriptors[descriptor])
        changes.update(planned)
        errors.extend(issues)
        for path in planned:
            print(f"{'UPDATE' if path.exists() else 'ADD'} {path.relative_to(ROOT)}")
        if not issues:
            for path in stale:
                print(f"EXTRA (not removed) {path.relative_to(ROOT)}")

    if errors:
        for error in errors:
            print(f"ERROR {error}")
        raise SystemExit("Unresolved terms or invalid entries; no changes written")

    if args.write:
        for path, payload in changes.items():
            path.write_text(
                json.dumps(payload, indent=4, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        print(f"Wrote {len(changes)} files; extra files were not removed")
    else:
        print(f"Dry run: {len(changes)} files would change; use --write to apply")


if __name__ == "__main__":
    main()
