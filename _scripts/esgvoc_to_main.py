# /// script
# requires-python = ">=3.12"
# dependencies = ["esgvoc>=7.4.0"]
# ///
"""Rebuild the JSON CV files of the `main` branch from esgvoc.

Writes CORDEX-CMIP7-AFT_<collection>.json and mip_era.json, in the format of
`main`, from the esgvoc snapshot of the project only. The tooling of `main`
(create-cv, create-json-schema, the HTML pages) then runs unchanged on them.

    uv run _scripts/esgvoc_to_main.py -o <main checkout>               # latest release
    uv run _scripts/esgvoc_to_main.py -o <main checkout> --version dev-latest

`--version` activates that snapshot first (`esgvoc use <project>@<version>`,
downloaded from the registry if needed); pass an empty value to keep the
active one.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import esgvoc.api as ev

PROJECT = "cordex-cmip7-aft"
PREFIX = "CORDEX-CMIP7-AFT"

# Source licenses, written as in CMIP6-style CVs
LICENSES = {
    "CC BY 4.0": "Creative Commons Attribution 4.0 International License "
    "(CC BY 4.0; https://creativecommons.org/licenses/by/4.0).",
}


def activate(version: str) -> None:
    """Activate a snapshot of the project, as `esgvoc use` does."""
    from esgvoc.cli.use import use

    use([f"{PROJECT}@{version}"], prerelease=False)


def drs_name(term) -> str:
    # Pattern terms (regex) have no drs_name
    return getattr(term, "drs_name", None) or term.id


def terms(collection: str) -> list:
    return sorted(ev.get_all_terms_in_collection(PROJECT, collection), key=drs_name)


def description(term) -> str:
    return (
        term.description
        or getattr(term, "long_name", None)
        or getattr(term, "name", None)
        or ""
    )


def described(collection: str, field: str = "description") -> dict[str, str]:
    """{drs_name: long name} of a collection; `field` is the term field to use."""
    return {
        drs_name(t): getattr(t, field, None) or description(t)
        for t in terms(collection)
    }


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
    if re.search(r"(?<!\\)[*+?\[\](){}|]", body):
        return None
    return re.sub(r"\\(.)", r"\1", body)


def values(collection: str) -> list[str]:
    """Allowed values of a single-valued attribute; regex terms become CMOR regexes."""
    out = []
    for term in terms(collection):
        regex = getattr(term, "regex", None)
        if not regex:
            out.append(drs_name(term))
        elif (literal := regex_to_literal(regex)) is not None:
            out.append(literal)
        else:
            out.extend(python_to_cmor_regex(regex))
    return out


def source(term, institutions: dict[str, str]) -> dict[str, Any]:
    license = getattr(term, "license", None)
    license_id = license.get("id") if isinstance(license, dict) else license
    entry = {
        "activity_participation": term.activity_participation,
        "cohort": term.cohort,
        "further_info_url": getattr(term, "further_info_url", None) or "",
        "institution_id": [
            institutions.get(org, org.upper()) for org in term.organisation_id or []
        ],
        "label": term.label,
        "label_extended": term.label_extended,
        "license": LICENSES.get(license_id, license_id or ""),
        "release_year": str(term.release_year or ""),
        "source_id": drs_name(term),
        "source_type": getattr(term, "source_type", None) or "",
    }
    # Same keys as on main, empty when esgvoc has no value: create-cv expects them all
    return entry


def build_files() -> dict[str, dict[str, Any]]:
    """File name -> content of every JSON CV file of `main`."""
    project = ev.get_project(PROJECT)
    specs = project.attr_specs
    drs = {spec.type.value: spec for spec in project.drs_specs.values()}
    institutions = {t.id: drs_name(t) for t in terms("institution_id")}

    def attr_name(spec) -> str:
        return spec.attr_field_name or spec.source_collection

    def long_name_field(collection: str) -> str:
        """Term field holding the long name of a collection (attr_specs source_collection_key)."""
        keys = [
            s.source_collection_key for s in specs if s.source_collection == collection
        ]
        return next((key for key in keys if key), "description")

    def template(drs_type: str) -> str:
        return "".join(
            f"<{part.source_collection}>"
            for part in drs[drs_type].parts
            if part.is_required
        )

    fixed = {
        "mip_era": values("mip_era"),
        "product": values("product"),
        "license": values("license"),
        "tracking_id": values("tracking_id"),
        "driving_variant_label": values("driving_variant_label"),
        "version_realization": values("version_realization"),
        "Conventions": values("conventions"),
    }
    collections = {
        "activity_id": described("activity_id"),
        "domain_id": {
            name: {"domain": domain, "domain_id": name}
            for name, domain in described(
                "domain_id", long_name_field("domain_id")
            ).items()
        },
        "driving_experiment_id": described(
            "driving_experiment_id", long_name_field("driving_experiment_id")
        ),
        "driving_institution_id": described("driving_institution_id"),
        "driving_source_id": {
            name: {"driving_source_id": name, "driving_source": text}
            for name, text in described(
                "driving_source_id", long_name_field("driving_source_id")
            ).items()
        },
        "frequency": described("frequency"),
        "institution_id": described("institution_id"),
        "license": fixed["license"],
        "project_id": described("project_id"),
        "required_global_attributes": [
            attr_name(spec) for spec in specs if spec.is_required
        ],
        "source_id": {drs_name(t): source(t, institutions) for t in terms("source_id")},
        "source_type": described("source_type"),
        "table_id": [
            drs_name(t) for t in ev.get_all_terms_in_collection(PROJECT, "table")
        ],
        "DRS": {
            "directory_path_template": template("directory"),
            "filename_template": template("file_name"),
        },
    }
    files = {
        f"{PREFIX}_{name}.json": {name: content}
        for name, content in collections.items()
    }
    files[f"{PREFIX}_fixed.json"] = fixed
    files["mip_era.json"] = {"mip_era": fixed["mip_era"]}
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Where to write the files",
    )
    parser.add_argument(
        "--version",
        default="latest",
        help="Snapshot to activate first: latest, dev-latest or a version (empty: keep the active one)",
    )
    args = parser.parse_args()

    if args.version:
        activate(args.version)
    for name, content in build_files().items():
        path = args.output_dir / name
        path.write_text(
            json.dumps(content, ensure_ascii=False, indent=4) + "\n", encoding="utf-8"
        )
        print(f"written: {path}")


if __name__ == "__main__":
    main()
