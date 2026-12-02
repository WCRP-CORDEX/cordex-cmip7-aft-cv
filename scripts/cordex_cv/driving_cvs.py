import json
from pathlib import Path
from urllib.request import Request, urlopen

from .common import write_json

CMIP7_CV_API = "https://esgvoc.ipsl.fr/api/v1/projects/cmip7/collections"
REPO_ROOT = Path(__file__).resolve().parents[2]
REQUEST_TIMEOUT = 30


def fetch_terms(collection: str) -> list[dict]:
    url = f"{CMIP7_CV_API}/{collection}/terms"
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        terms = json.load(response)
    if not isinstance(terms, list):
        raise ValueError(f"Expected a list of CMIP7 {collection} terms from {url}")
    return terms


def build_driving_source_id(terms: list[dict]) -> dict:
    sources = {}
    for term in terms:
        source_id = _required_string(term, "drs_name", "source")
        description = _required_string(term, "description", "source")
        sources[source_id] = {
            "driving_source_id": source_id,
            "driving_source": description,
        }
    if not sources:
        raise ValueError("The CMIP7 source collection contains no terms")
    return {"driving_source_id": dict(sorted(sources.items()))}


def build_driving_institution_id(terms: list[dict]) -> dict:
    institutions = {}
    priorities = {}
    for term in terms:
        for institution in _iter_institutions(term):
            institution_id = _required_string(
                institution, "drs_name", "institution"
            )
            description = _required_string(
                institution, "description", "institution"
            )
            term_type = institution.get("type")
            priority = 0 if term_type == "institution" else 1

            if institution_id not in institutions or priority < priorities[institution_id]:
                institutions[institution_id] = description
                priorities[institution_id] = priority
            elif (
                priority == priorities[institution_id]
                and institutions[institution_id] != description
            ):
                raise ValueError(
                    f"Conflicting CMIP7 institution descriptions for {institution_id}"
                )
    if not institutions:
        raise ValueError("The CMIP7 institution collection contains no terms")
    return {"driving_institution_id": dict(sorted(institutions.items()))}


def build_driving_experiment_id(terms: list[dict]) -> dict:
    experiments = {}
    for term in terms:
        experiment_id = _required_string(term, "id", "experiment")
        if experiment_id not in {"historical", "esm-hist"} and not experiment_id.startswith(
            ("scen7-", "esm-scen7-")
        ):
            continue

        drs_name = _required_string(term, "drs_name", "experiment")
        description = _required_string(term, "description", "experiment")
        if drs_name in experiments and experiments[drs_name] != description:
            raise ValueError(f"Conflicting CMIP7 experiment descriptions for {drs_name}")
        experiments[drs_name] = description
    if not experiments:
        raise ValueError("No CMIP7 experiments matched the driving experiment filters")
    return {"driving_experiment_id": dict(sorted(experiments.items()))}


def update_driving_cvs() -> None:
    source_cv = build_driving_source_id(fetch_terms("source"))
    institution_cv = build_driving_institution_id(fetch_terms("institution"))
    experiment_cv = build_driving_experiment_id(fetch_terms("experiment"))

    tables = {
        "driving_source_id": source_cv,
        "driving_institution_id": institution_cv,
        "driving_experiment_id": experiment_cv,
    }
    for table_name, table in tables.items():
        path = REPO_ROOT / f"CORDEX-CMIP7-AFT_{table_name}.json"
        write_json(path, table)
        print(f"Updated {path.name}")


def _iter_institutions(term: dict):
    yield term
    members = term.get("members", [])
    if not isinstance(members, list):
        raise ValueError("CMIP7 institution members must be a list")
    for member in members:
        yield from _iter_institutions(member)


def _required_string(term: dict, field: str, collection: str) -> str:
    value = term.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(
            f"CMIP7 {collection} term must include a non-empty {field!r}"
        )
    return value


if __name__ == "__main__":
    update_driving_cvs()
