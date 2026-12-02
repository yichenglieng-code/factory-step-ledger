import json

import pytest

from factory_step_ledger.catalog import CatalogError, load_catalog


def test_builtin_catalog_has_the_four_categories(catalog):
    assert set(catalog.categories) == {
        "olt",
        "olt_line_card",
        "optic_pluggable",
        "standalone_ont_onu",
    }


def test_every_category_requires_software_integration_and_testing(catalog):
    # The reason this project exists: for each of the four categories the BEAD BABA
    # waiver lists both steps among those that must be performed in the US (S2, W).
    for category in catalog.categories:
        steps = catalog.category_steps(category)
        assert "software_integration" in steps
        assert "testing_and_quality_assurance" in steps


def test_every_entry_cites_a_listed_source(catalog):
    source_ids = {source["id"] for source in catalog.sources}
    for entry in [*catalog.steps.values(), *catalog.categories.values()]:
        assert entry["source"] in source_ids
    for source in catalog.sources:
        assert source["url"].startswith("https://")


def test_station_recordable_steps_default(catalog):
    assert catalog.station_recordable_steps == (
        "software_integration",
        "testing_and_quality_assurance",
    )


def test_unknown_category_names_the_known_ones(catalog):
    with pytest.raises(CatalogError, match="olt_line_card"):
        catalog.category_steps("router")


def test_loads_a_custom_catalog_file(tmp_path):
    path = tmp_path / "custom.json"
    path.write_text(
        json.dumps(
            {
                "catalog_id": "customer-x",
                "title": "Customer X final assembly rule",
                "verified_on": "2026-12-01",
                "steps": {"final_assembly": {"label": "Final assembly"}},
                "categories": {"radio": {"steps": ["final_assembly"]}},
                "station_recordable_steps": ["final_assembly"],
            }
        )
    )
    custom = load_catalog(path)
    assert custom.catalog_id == "customer-x"
    assert custom.category_steps("radio") == ("final_assembly",)


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d["categories"]["radio"]["steps"].append("nope"), "undefined step"),
        (lambda d: d["steps"].update({"Bad-Id": {"label": "x"}}), "lower_snake_case"),
        (lambda d: d.update({"station_recordable_steps": ["nope"]}), "station_recordable"),
        (lambda d: d["steps"]["final_assembly"].update({"source": "Z"}), "not in sources"),
        (lambda d: d.pop("catalog_id"), "catalog_id is required"),
    ],
)
def test_rejects_malformed_catalogs(tmp_path, mutate, message):
    doc = {
        "catalog_id": "customer-x",
        "title": "t",
        "verified_on": "2026-12-01",
        "steps": {"final_assembly": {"label": "Final assembly"}},
        "categories": {"radio": {"steps": ["final_assembly"]}},
    }
    mutate(doc)
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(CatalogError, match=message):
        load_catalog(path)


def test_missing_catalog_reference():
    with pytest.raises(CatalogError, match="not a built-in catalog"):
        load_catalog("no-such-catalog")
