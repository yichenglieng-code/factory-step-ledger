"""Requirement catalogs: which manufacturing steps a rule requires, per product category.

A catalog is data, not code, and every entry names the source it rests on. The built-in
catalog encodes the BEAD Build America, Buy America waiver's process lists; a user can
supply their own JSON file in the same shape for another program or a customer rule.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from .profile import STEP_ID

BUILTIN = {"bead-baba-2024": "bead_baba_2024.json"}
DEFAULT_CATALOG = "bead-baba-2024"


class CatalogError(ValueError):
    """A catalog could not be found or is malformed."""


@dataclass(frozen=True)
class Catalog:
    catalog_id: str
    title: str
    verified_on: str
    sources: tuple[dict[str, Any], ...]
    steps: dict[str, dict[str, Any]]
    categories: dict[str, dict[str, Any]]
    station_recordable_steps: tuple[str, ...]

    def category_steps(self, category: str) -> tuple[str, ...]:
        try:
            return tuple(self.categories[category]["steps"])
        except KeyError:
            known = ", ".join(sorted(self.categories))
            raise CatalogError(f"unknown category {category!r}; known: {known}") from None

    def summary(self) -> dict[str, str]:
        return {
            "catalog_id": self.catalog_id,
            "title": self.title,
            "verified_on": self.verified_on,
        }


def load_catalog(ref: str | Path = DEFAULT_CATALOG) -> Catalog:
    """Load a built-in catalog by id, or a catalog JSON file by path."""
    if isinstance(ref, str) and ref in BUILTIN:
        text = (resources.files("factory_step_ledger") / "catalogs" / BUILTIN[ref]).read_text(
            encoding="utf-8"
        )
        origin = ref
    else:
        path = Path(ref)
        if not path.is_file():
            known = ", ".join(sorted(BUILTIN))
            raise CatalogError(f"{ref}: not a built-in catalog ({known}) and not a file")
        text = path.read_text(encoding="utf-8")
        origin = str(path)
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CatalogError(f"{origin}: not valid JSON: {exc}") from exc
    return _parse(doc, origin)


def _parse(doc: Any, origin: str) -> Catalog:
    if not isinstance(doc, dict):
        raise CatalogError(f"{origin}: top level must be an object")
    for key in ("catalog_id", "title", "verified_on"):
        if not isinstance(doc.get(key), str) or not doc[key]:
            raise CatalogError(f"{origin}: {key} is required")

    sources = doc.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
        raise CatalogError(f"{origin}: sources must be a list of objects")
    source_ids = {s.get("id") for s in sources}

    steps = doc.get("steps")
    if not isinstance(steps, dict) or not steps:
        raise CatalogError(f"{origin}: steps must be a non-empty object")
    for step_id, step in steps.items():
        if not STEP_ID.match(step_id):
            raise CatalogError(f"{origin}: step id {step_id!r} must be lower_snake_case")
        if not isinstance(step, dict) or not isinstance(step.get("label"), str):
            raise CatalogError(f"{origin}: steps.{step_id} needs a label")
        _check_source(step, source_ids, f"{origin}: steps.{step_id}")

    categories = doc.get("categories")
    if not isinstance(categories, dict) or not categories:
        raise CatalogError(f"{origin}: categories must be a non-empty object")
    for category_id, category in categories.items():
        where = f"{origin}: categories.{category_id}"
        if not isinstance(category, dict) or not isinstance(category.get("steps"), list):
            raise CatalogError(f"{where} needs a steps list")
        unknown = [s for s in category["steps"] if s not in steps]
        if unknown:
            raise CatalogError(f"{where} names undefined step(s): {', '.join(unknown)}")
        _check_source(category, source_ids, where)

    recordable = doc.get("station_recordable_steps", [])
    if not isinstance(recordable, list) or any(s not in steps for s in recordable):
        raise CatalogError(f"{origin}: station_recordable_steps must list defined steps")

    return Catalog(
        catalog_id=doc["catalog_id"],
        title=doc["title"],
        verified_on=doc["verified_on"],
        sources=tuple(sources),
        steps=steps,
        categories=categories,
        station_recordable_steps=tuple(recordable),
    )


def _check_source(entry: dict[str, Any], source_ids: set[Any], where: str) -> None:
    source = entry.get("source")
    if source is not None and source not in source_ids:
        raise CatalogError(f"{where} cites source {source!r}, which is not in sources")
