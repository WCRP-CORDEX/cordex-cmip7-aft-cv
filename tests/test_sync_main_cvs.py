import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


script = Path(__file__).resolve().parents[1] / "_scripts" / "sync_main_cvs.py"
spec = importlib.util.spec_from_file_location("sync_main_cvs", script)
assert spec is not None and spec.loader is not None
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


def collection(tmp_path, name):
    directory = tmp_path / name
    directory.mkdir()
    (directory / "000_context.jsonld").write_text('{"@context": {}}', encoding="utf-8")
    return directory


def test_plan_preserves_other_project_fields_and_reports_extras(tmp_path):
    directory = collection(tmp_path, "driving_experiment_id")
    path = directory / "historical.json"
    path.write_text(
        json.dumps({
            "@context": "000_context.jsonld",
            "id": "historical",
            "type": "experiment",
            "experiment": "old",
            "custom": "keep",
        }),
        encoding="utf-8",
    )
    extra = directory / "ssp245.json"
    extra.write_text("{}", encoding="utf-8")

    changes, stale, errors = sync.plan_collection(
        tmp_path,
        "driving_experiment_id",
        {"historical": "new", "evaluation": "reanalysis"},
        [
            SimpleNamespace(id="historical", drs_name="historical"),
            SimpleNamespace(id="evaluation", drs_name="evaluation"),
        ],
    )

    assert not errors
    assert stale == [extra]
    assert changes[path]["custom"] == "keep"
    assert changes[path]["experiment"] == "new"
    assert changes[directory / "evaluation.json"]["experiment"] == "reanalysis"
    assert json.loads(path.read_text(encoding="utf-8"))["experiment"] == "old"


def test_plan_reports_missing_and_conflicting_universe_matches(tmp_path):
    collection(tmp_path, "source_id")
    entries = {
        "Missing": {"label_extended": "Missing", "release_year": "2024"},
        "WRF461U": {"label_extended": "WRF", "release_year": "2024"},
    }
    terms = [
        SimpleNamespace(id="wrf461u", drs_name="WRF461U"),
        SimpleNamespace(id="another", drs_name="WRF461U"),
    ]

    changes, _, errors = sync.plan_collection(tmp_path, "source_id", entries, terms)

    assert not changes
    assert len(errors) == 2
    assert any("found 0" in error for error in errors)
    assert any("found 2" in error for error in errors)


def test_plan_refuses_to_replace_an_existing_term_identity(tmp_path):
    directory = collection(tmp_path, "institution_id")
    path = directory / "ifca.json"
    path.write_text('{"id": "other", "type": "organisation"}', encoding="utf-8")

    changes, _, errors = sync.plan_collection(
        tmp_path,
        "institution_id",
        {"IFCA": "IFCA description"},
        [SimpleNamespace(id="ifca", drs_name="IFCA")],
    )

    assert not changes
    assert len(errors) == 1
    assert "conflicting id" in errors[0]


@pytest.mark.parametrize("identifier", ["../outside", "group/member"])
def test_plan_rejects_unsafe_universe_identifiers(tmp_path, identifier):
    collection(tmp_path, "institution_id")

    changes, _, errors = sync.plan_collection(
        tmp_path,
        "institution_id",
        {"IFCA": "IFCA description"},
        [SimpleNamespace(id=identifier, drs_name="IFCA")],
    )

    assert not changes
    assert "Invalid universe identifier" in errors[0]
