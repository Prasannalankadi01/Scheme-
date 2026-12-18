"""Loads scheme definitions once from master_schemes.json and data/rules/*.json."""
import json
from functools import lru_cache

from .core.config import settings

UNION_TERRITORIES = {
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra & Nagar Haveli and Daman & Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
}


def _load_json_list(path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def load_schemes() -> dict[str, dict]:
    """Load the active scheme catalog once (demo-only in tests, live master catalog otherwise)."""
    schemes: dict[str, dict] = {}
    rules_dir = settings.data_dir / "rules"
    demo_path = rules_dir / "demo_schemes.json"
    master_path = settings.data_dir / "schemes" / "processed" / "master_schemes.json"

    if settings.use_demo_catalog:
        for scheme in _load_json_list(demo_path):
            schemes[scheme["id"]] = scheme
        return schemes

    if master_path.is_file():
        for scheme in _load_json_list(master_path):
            schemes[scheme["id"]] = scheme

    for path in sorted(rules_dir.glob("*.json")):
        if path.name == "demo_schemes.json" and schemes:
            continue
        for scheme in _load_json_list(path):
            if scheme["id"] in schemes and not master_path.is_file():
                raise ValueError(f"Duplicate scheme id {scheme['id']} in {path.name}")
            schemes[scheme["id"]] = scheme

    if not schemes:
        for scheme in _load_json_list(demo_path):
            schemes[scheme["id"]] = scheme
    return schemes


@lru_cache
def load_attribution() -> dict:
    """Load dataset attribution metadata if present."""
    path = settings.data_dir / "schemes" / "processed" / "attribution.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def get_catalog_facets() -> dict:
    """Precompute filter dropdown options for the loaded catalog."""
    schemes = load_schemes().values()
    levels = sorted({s["level"] for s in schemes})
    all_states = sorted({s["state"] for s in schemes})
    states = sorted({s["state"] for s in schemes if s["level"] == "State"})
    union_territories = sorted({
        s["state"] for s in schemes
        if s["level"] == "Union Territory" or s["state"] in UNION_TERRITORIES
    })
    categories = sorted({s["category"] for s in schemes})
    statuses = sorted({
        s.get("verification_status", "demo" if s.get("demo") else "needs_verification")
        for s in schemes
    })
    return {
        "levels": levels,
        "states": states,
        "union_territories": union_territories,
        "all_states": all_states,
        "categories": categories,
        "verification_statuses": statuses,
    }
