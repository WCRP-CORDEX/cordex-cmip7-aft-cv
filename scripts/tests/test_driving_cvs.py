import pytest

from cordex_cv.driving_cvs import (
    build_driving_experiment_id,
    build_driving_institution_id,
    build_driving_source_id,
)


def test_build_driving_source_id_uses_drs_name_and_description():
    result = build_driving_source_id(
        [
            {"drs_name": "Model-B", "description": "Second model"},
            {"drs_name": "Model-A", "description": "First model"},
        ]
    )

    assert result == {
        "driving_source_id": {
            "Model-A": {
                "driving_source_id": "Model-A",
                "driving_source": "First model",
            },
            "Model-B": {
                "driving_source_id": "Model-B",
                "driving_source": "Second model",
            },
        }
    }


def test_build_driving_institution_id_includes_organizations_and_members():
    result = build_driving_institution_id(
        [
            {
                "drs_name": "Consortium",
                "description": "Consortium description",
                "type": "organisation",
                "members": [
                    {
                        "drs_name": "Institute",
                        "description": "Institute description",
                        "type": "institution",
                    }
                ],
            }
        ]
    )

    assert result == {
        "driving_institution_id": {
            "Consortium": "Consortium description",
            "Institute": "Institute description",
        }
    }


def test_build_driving_institution_id_prefers_member_description():
    result = build_driving_institution_id(
        [
            {
                "drs_name": "AWI",
                "description": "Organization description",
                "type": "organisation",
                "members": [
                    {
                        "drs_name": "AWI",
                        "description": "Institution description",
                        "type": "institution",
                    }
                ],
            }
        ]
    )

    assert result == {"driving_institution_id": {"AWI": "Institution description"}}


def test_build_driving_experiment_id_keeps_only_requested_patterns():
    result = build_driving_experiment_id(
        [
            {"id": "historical", "drs_name": "historical", "description": "Historical"},
            {"id": "esm-hist", "drs_name": "esm-hist", "description": "ESM historical"},
            {
                "id": "scen7-h-aer",
                "drs_name": "scen7-h-Aer",
                "description": "Scenario with aerosols",
            },
            {
                "id": "esm-scen7-l",
                "drs_name": "esm-scen7-l",
                "description": "ESM low scenario",
            },
            {"id": "pi-control", "drs_name": "piControl", "description": "Control"},
        ]
    )

    assert result == {
        "driving_experiment_id": {
            "esm-hist": "ESM historical",
            "esm-scen7-l": "ESM low scenario",
            "historical": "Historical",
            "scen7-h-Aer": "Scenario with aerosols",
        }
    }


def test_build_driving_experiment_id_fails_when_no_terms_match():
    with pytest.raises(ValueError, match="No CMIP7 experiments matched"):
        build_driving_experiment_id(
            [{"id": "pi-control", "drs_name": "piControl", "description": "Control"}]
        )
