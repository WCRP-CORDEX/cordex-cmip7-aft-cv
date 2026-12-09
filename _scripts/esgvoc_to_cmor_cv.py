# /// script
# requires-python = ">=3.12"
# dependencies = ["esgvoc>=7.4.0"]
# ///
"""Build the CMOR CV table (CORDEX-CMIP7-AFT_CV.json) from esgvoc only.

The table has the same layout as the one built on `main` by `create-cv`
(scripts/cordex_cv/cv.py), but every value comes from the esgvoc snapshot
of the project: no JSON file of this repository is read.

    uv run _scripts/esgvoc_to_cmor_cv.py                      # latest release
    uv run _scripts/esgvoc_to_cmor_cv.py --version dev-latest
    uv run _scripts/esgvoc_to_cmor_cv.py --compare main_CV.json

`--version` activates that snapshot first (`esgvoc use <project>@<version>`,
downloaded from the registry if needed). `--compare` prints the differences
with another CV table, e.g. the one `create-cv` builds from `main`.

What comes from where:
- required_global_attributes: required entries of the project attr_specs
- DRS templates: the project drs_specs (directory and file name parts)
- one entry per collection, keyed by the term drs_name; the long name
  (domain, driving_experiment, ...) is the term field named by the attr_specs
  `source_collection_key`
- single-valued attributes (mip_era, product, Conventions, ...): the drs_name
  of their only term; regex terms are converted to CMOR (POSIX) regexes
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import esgvoc.api as ev

PROJECT = "cordex-cmip7-aft"
TABLE_PREFIX = "CORDEX-CMIP7-AFT"

# Collections written as {drs_name: {<collection>: drs_name, <long name>: value}}
NAMED_COLLECTIONS = {
    "domain_id": "domain",
    "driving_source_id": "driving_source",
    "driving_experiment_id": "driving_experiment",
}
# Attributes with a single allowed value or pattern, written as a list
SINGLE_VALUE_COLLECTIONS = [
    "mip_era",
    "product",
    "license",
    "tracking_id",
    "driving_variant_label",
    "version_realization",
    "conventions",
]


def activate(version: str) -> None:
    """Activate a snapshot of the project, as `esgvoc use` does."""
    from esgvoc.cli.use import use

    use([f"{PROJECT}@{version}"], prerelease=False)


def drs_name(term) -> str:
    # Pattern terms (regex) have no drs_name
    return getattr(term, "drs_name", None) or term.id


def terms(collection: str) -> list:
    return sorted(ev.get_all_terms_in_collection(PROJECT, collection), key=drs_name)


def attr_name(spec) -> str:
    return spec.attr_field_name or spec.source_collection


def long_name_key(specs, collection: str, attr: str) -> str:
    """Term field holding the long name of an attribute (attr_specs source_collection_key)."""
    for spec in specs:
        if spec.source_collection == collection and attr_name(spec) == attr:
            return spec.source_collection_key or "description"
    return "description"


def description(term) -> str:
    return (
        term.description
        or getattr(term, "long_name", None)
        or getattr(term, "name", None)
        or ""
    )


def python_to_cmor_regex(regex: str) -> list[str]:
    """Convert a Python regex to the POSIX basic regexes CMOR expects.

    Only the constructs used by the CVs are handled: alternatives inside a
    group are expanded into one regex each, `\\d`, `+`, `?` and `{m,n}` are
    rewritten, and the leading `^` is dropped as in the CMOR tables.
    """
    regex = regex.removeprefix("^")
    group = re.search(r"\(([^()]*\|[^()]*)\)", regex)
    if group:
        return [
            converted
            for option in group.group(1).split("|")
            for converted in python_to_cmor_regex(
                regex[: group.start()] + option + regex[group.end() :]
            )
        ]
    out, i = [], 0
    while i < len(regex):
        char = regex[i]
        if char == "\\" and i + 1 < len(regex):
            nxt = regex[i + 1]
            out.append(
                "[[:digit:]]" if nxt == "d" else "/" if nxt == "/" else char + nxt
            )
            i += 2
            continue
        if char == "{":
            end = regex.index("}", i)
            out.append("\\{" + regex[i + 1 : end] + "\\}")
            i = end + 1
            continue
        out.append(
            {"+": "\\{1,\\}", "?": "\\{0,1\\}", "(": "\\(", ")": "\\)"}.get(char, char)
        )
        i += 1
    return ["".join(out)]


def regex_to_literal(regex: str) -> str | None:
    """Return the only value a regex matches (e.g. a license URL), or None."""
    body = (
        regex.removeprefix("^")
        .removesuffix("$")
        .removesuffix("\\/?")
        .removesuffix("/?")
    )
    literal = re.sub(r"\\(.)", r"\1", body)
    if re.search(r"(?<!\\)[*+?\[\](){}|]", body):
        return None
    return literal


def single_values(collection: str) -> list[str]:
    values = []
    for term in terms(collection):
        regex = getattr(term, "regex", None)
        if not regex:
            values.append(drs_name(term))
        elif (literal := regex_to_literal(regex)) is not None:
            values.append(literal)
        else:
            values.extend(python_to_cmor_regex(regex))
    return values


def source_entry(term, license: str, institutions: dict[str, str]) -> dict[str, Any]:
    entry = {
        "activity_participation": term.activity_participation,
        "cohort": term.cohort,
        "institution_id": [
            institutions.get(org, org) for org in term.organisation_id or []
        ],
        "label": term.label,
        # Same rule as create-cv on main: the project license, not the source one
        "license": license,
        "source_id": term.drs_name,
        "source_type": getattr(term, "source_type", None),
        "source": getattr(term, "source", None),
    }
    return {key: value for key, value in entry.items() if value is not None}


def build_cv() -> dict[str, Any]:
    project = ev.get_project(PROJECT)
    specs = project.attr_specs
    drs = {str(spec.type.value): spec for spec in project.drs_specs.values()}
    single = {
        collection: single_values(collection) for collection in SINGLE_VALUE_COLLECTIONS
    }
    institutions = {term.id: term.drs_name for term in terms("institution_id")}

    def described(collection):
        return {term.drs_name: description(term) for term in terms(collection)}

    def named(collection):
        attr = NAMED_COLLECTIONS[collection]
        key = long_name_key(specs, collection, attr)
        return {
            term.drs_name: {
                collection: term.drs_name,
                attr: getattr(term, key, None) or description(term),
            }
            for term in terms(collection)
        }

    cv = {
        "required_global_attributes": [
            attr_name(spec) for spec in specs if spec.is_required
        ],
        "activity_id": described("activity_id"),
        "project_id": described("project_id"),
        "domain_id": named("domain_id"),
        "institution_id": described("institution_id"),
        "driving_source_id": named("driving_source_id"),
        "source_id": {
            term.drs_name: source_entry(term, single["license"][0], institutions)
            for term in terms("source_id")
        },
        "source_type": described("source_type"),
        "frequency": described("frequency"),
        "DRS": {
            "directory_path_template": "".join(
                f"<{part.source_collection}>"
                for part in drs["directory"].parts
                if part.is_required
            ),
            "filename_template": "".join(
                f"<{part.source_collection}>"
                for part in drs["file_name"].parts
                if part.is_required
            ),
        },
        "driving_experiment_id": named("driving_experiment_id"),
    }
    for collection, values in single.items():
        name = next(
            (attr_name(s) for s in specs if s.source_collection == collection),
            collection,
        )
        cv[name] = values
    return {"CV": cv}


def compare(cv: dict[str, Any], reference: dict[str, Any]) -> None:
    """Print, per CV entry, what differs from a reference CV table."""
    new, ref = cv["CV"], reference["CV"]
    for key in dict.fromkeys([*ref, *new]):
        if key not in new or key not in ref:
            print(f"{key}: only in {'reference' if key in ref else 'esgvoc'}")
            continue
        a, b = new[key], ref[key]
        if key == "required_global_attributes":
            a, b = sorted(a), sorted(b)
        if a == b:
            print(f"{key}: identical")
        elif isinstance(a, dict) and isinstance(b, dict):
            changed = [k for k in a.keys() & b.keys() if a[k] != b[k]]
            print(
                f"{key}: {len(b.keys() - a.keys())} only in reference, "
                f"{len(a.keys() - b.keys())} only in esgvoc, {len(changed)} different"
            )
            for label, ids in [
                ("only in reference", b.keys() - a.keys()),
                ("only in esgvoc", a.keys() - b.keys()),
            ]:
                if ids:
                    print(
                        f"    {label}: {', '.join(sorted(ids)[:8])}{' ...' if len(ids) > 8 else ''}"
                    )
            for k in sorted(changed)[:3]:
                print(
                    f"    {k}:\n      esgvoc   : {json.dumps(a[k], ensure_ascii=False)[:200]}"
                    f"\n      reference: {json.dumps(b[k], ensure_ascii=False)[:200]}"
                )
        else:
            print(f"{key}: different\n    esgvoc   : {a}\n    reference: {b}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "-o", "--output", type=Path, default=Path(f"{TABLE_PREFIX}_CV.json")
    )
    parser.add_argument(
        "--version",
        default="latest",
        help="Snapshot to activate first: latest, dev-latest or a version (empty: keep the active one)",
    )
    parser.add_argument(
        "--compare", type=Path, help="CV table to compare with (e.g. built on main)"
    )
    args = parser.parse_args()

    if args.version:
        activate(args.version)
    cv = build_cv()
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(cv, f, ensure_ascii=False, indent=4)
    print(f"written: {args.output}")
    if args.compare:
        compare(cv, json.loads(args.compare.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
