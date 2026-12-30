"""Resolve financial visibility before aggregation, including country-only filters."""
from dataclasses import dataclass
from typing import Optional

from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


@dataclass(frozen=True)
class FinanceScope:
    plants: frozenset[str]
    entities: frozenset[str]
    companies: frozenset[str]
    complete_companies: bool
    complete_entities: bool
    authorized_plants: frozenset[str]

    def shipment_allowed(self, row):
        # Attribute to the selected owner. A global user can investigate
        # inbound cross-border shipments, but both endpoints require access.
        return (row["ownership_entity"] in self.entities
                and row["to_plant"] in self.authorized_plants
                and row["from_plant"] in self.authorized_plants
                and (row["to_plant"] in self.plants or row["from_plant"] in self.plants))


def restricted(actor):
    return not (actor.is_global_countries() and actor.is_global_entities() and actor.is_global_plants())


def financial_scope(actor, country=None, entity=None, plant=None, db_path=DEFAULT_DB_PATH) -> Optional[FinanceScope]:
    country = None if not country or country.upper() == "ALL" else country.upper()
    entity = None if entity in ("ALL", "All entities") else entity
    plant = None if plant in ("ALL", "All plants") else plant
    if not (country or entity or plant) and not restricted(actor):
        return None

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT country, entity_id, plant_id, company_code FROM D16_organization_master").fetchall()
    finally:
        conn.close()
    authorized = [r for r in rows if actor.is_country_allowed(r["country"])
                  and actor.is_entity_allowed(r["entity_id"]) and actor.is_plant_allowed(r["plant_id"])]
    selected = [r for r in authorized if (not country or r["country"] == country)
                and (not entity or r["entity_id"] == entity)
                and (not plant or r["plant_id"] == plant)]
    plants = frozenset(r["plant_id"] for r in selected)
    entities = frozenset(r["entity_id"] for r in selected)
    companies = frozenset(r["company_code"] for r in selected)
    return FinanceScope(plants, entities, companies,
                        bool(companies) and all(r["plant_id"] in plants for r in rows if r["company_code"] in companies),
                        bool(entities) and all(r["plant_id"] in plants for r in rows if r["entity_id"] in entities),
                        frozenset(r["plant_id"] for r in authorized))
