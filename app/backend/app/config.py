"""Application configuration and dataset schema registry."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from dotenv import load_dotenv
from pydantic import BaseModel, Field

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent

# Load .env from project root or backend directory if present
load_dotenv(PROJECT_ROOT / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)


class DatasetSpec(BaseModel):
    """Metadata and validation specification for a single CSV dataset."""

    name: str
    filename: str
    business_purpose: str
    primary_key: str
    required_columns: List[str]
    column_aliases: Dict[str, str] = Field(default_factory=dict)
    core_p02: bool = False


DATASET_SPECS: List[DatasetSpec] = [
    DatasetSpec(
        name="countries",
        filename="countries.csv",
        business_purpose="Country master and reporting regions",
        primary_key="country_id",
        required_columns=["country_id", "country_name", "country_code", "local_currency", "region"],
        core_p02=True,
    ),
    DatasetSpec(
        name="entities",
        filename="entities.csv",
        business_purpose="Legal entities participating in product flows",
        primary_key="entity_id",
        required_columns=["entity_id", "entity_name", "country_id", "entity_type", "local_currency", "active_from", "active_to"],
        core_p02=True,
    ),
    DatasetSpec(
        name="plants",
        filename="plants.csv",
        business_purpose="Manufacturing and distribution plant sites",
        primary_key="plant_id",
        required_columns=["plant_id", "plant_name", "entity_id", "plant_type", "location", "active_status"],
        core_p02=True,
    ),
    DatasetSpec(
        name="materials",
        filename="materials.csv",
        business_purpose="Material master and classifications",
        primary_key="material_id",
        required_columns=["material_id", "material_name", "material_type", "material_group", "base_uom", "active_status"],
        core_p02=True,
    ),
    DatasetSpec(
        name="material_plant_master",
        filename="material_plant_master.csv",
        business_purpose="Available material-location combinations",
        primary_key="material_plant_id",
        required_columns=["material_plant_id", "material_id", "plant_id", "procurement_type", "manufacturing_enabled", "active_from", "active_to"],
        core_p02=True,
    ),
    DatasetSpec(
        name="bom_headers",
        filename="bom_headers.csv",
        business_purpose="Planned BOM headers, versions, and validity",
        primary_key="bom_id",
        required_columns=["bom_id", "parent_material_id", "plant_id", "bom_version", "base_output_quantity", "output_uom", "valid_from", "valid_to", "active_status"],
        core_p02=True,
    ),
    DatasetSpec(
        name="bom_components",
        filename="bom_components.csv",
        business_purpose="Planned BOM component dependencies",
        primary_key="bom_component_id",
        required_columns=["bom_component_id", "bom_id", "component_material_id", "required_quantity", "component_uom", "expected_scrap_percentage"],
        core_p02=True,
    ),
    DatasetSpec(
        name="intercompany_transactions",
        filename="intercompany_transactions.csv",
        business_purpose="Recorded intercompany transfers between legal entities",
        primary_key="transaction_id",
        required_columns=[
            "transaction_id", "transaction_date", "shipment_date", "receipt_date",
            "seller_entity_id", "buyer_entity_id", "source_plant_id", "destination_plant_id",
            "material_id", "quantity", "uom", "transfer_price_id", "unit_transfer_price",
            "transaction_currency", "transaction_amount", "transaction_status",
            "source_batch_id", "destination_batch_id",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="transfer_price_history",
        filename="transfer_price_history.csv",
        business_purpose="Historical transfer-price periods and markup revisions",
        primary_key="transfer_price_id",
        required_columns=[
            "transfer_price_id", "material_id", "seller_entity_id", "buyer_entity_id",
            "pricing_group", "base_cost", "markup_percentage", "unit_transfer_price",
            "currency", "valid_from", "valid_to", "price_change_reason",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="process_orders",
        filename="process_orders.csv",
        business_purpose="Recorded manufacturing process orders",
        primary_key="process_order_id",
        required_columns=[
            "process_order_id", "plant_id", "entity_id", "output_material_id", "bom_id",
            "planned_output_quantity", "planned_start_date", "actual_start_date",
            "completion_date", "order_status",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="material_consumption",
        filename="material_consumption.csv",
        business_purpose="Actual input consumption by process order",
        primary_key="consumption_id",
        required_columns=[
            "consumption_id", "process_order_id", "input_material_id", "plant_id",
            "consumption_date", "planned_quantity", "actual_quantity", "uom",
            "inventory_batch_id", "actual_unit_cost", "cost_currency",
            "actual_consumption_cost", "baseline_unit_cost",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="production_output",
        filename="production_output.csv",
        business_purpose="Actual production outputs by process order",
        primary_key="production_output_id",
        required_columns=[
            "production_output_id", "process_order_id", "material_id", "plant_id",
            "production_date", "output_batch_id", "actual_output_quantity", "uom",
            "yield_percentage",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="inventory_movements",
        filename="inventory_movements.csv",
        business_purpose="Plant-level goods movements and batch receipts",
        primary_key="movement_id",
        required_columns=[
            "movement_id", "movement_date", "material_id", "plant_id",
            "inventory_batch_id", "movement_type", "signed_quantity", "uom",
            "unit_cost", "group_unit_cost", "currency",
            "reference_document_type", "reference_document_id",
        ],
        core_p02=True,
    ),
    DatasetSpec(
        name="inventory_snapshots",
        filename="inventory_snapshots.csv",
        business_purpose="Monthly batch-level opening and closing inventory balances",
        primary_key="inventory_snapshot_id",
        required_columns=[
            "inventory_snapshot_id", "snapshot_date", "material_id", "plant_id",
            "inventory_batch_id", "opening_quantity", "receipt_quantity",
            "consumption_quantity", "shipment_quantity", "closing_quantity",
            "unit_inventory_cost", "inventory_value", "currency",
        ],
    ),
    DatasetSpec(
        name="external_sales",
        filename="external_sales.csv",
        business_purpose="External customer sales of finished goods",
        primary_key="sales_id",
        required_columns=[
            "sales_id", "sales_date", "selling_entity_id", "selling_plant_id",
            "customer_country_id", "material_id", "inventory_batch_id",
            "quantity", "uom", "unit_selling_price", "sales_currency", "total_revenue",
        ],
    ),
    DatasetSpec(
        name="logistics_customs_costs",
        filename="logistics_customs_costs.csv",
        business_purpose="Freight, handling, and customs costs per intercompany transfer",
        primary_key="cost_id",
        required_columns=[
            "cost_id", "transaction_id", "responsible_entity_id",
            "transportation_cost", "handling_cost", "customs_value",
            "customs_duty_rate", "customs_duty_amount", "other_external_cost", "currency",
        ],
    ),
    DatasetSpec(
        name="actual_manufacturing_costs",
        filename="actual_manufacturing_costs.csv",
        business_purpose="Actual manufacturing cost breakdown by process order (P05 reference)",
        primary_key="manufacturing_cost_id",
        required_columns=[
            "manufacturing_cost_id", "process_order_id", "actual_material_cost",
            "actual_labor_cost", "actual_overhead_cost", "actual_total_manufacturing_cost",
            "actual_output_quantity", "actual_cost_per_unit", "currency",
        ],
    ),
    DatasetSpec(
        name="standard_costs",
        filename="standard_costs.csv",
        business_purpose="Order-level baseline standard cost estimates (P05 reference)",
        primary_key="standard_cost_id",
        required_columns=[
            "standard_cost_id", "material_id", "plant_id", "valid_from", "valid_to",
            "standard_material_cost_per_unit", "standard_labor_cost_per_unit",
            "standard_overhead_cost_per_unit", "standard_total_cost_per_unit",
            "currency", "process_order_id",
        ],
    ),
    DatasetSpec(
        name="exchange_rates",
        filename="exchange_rates.csv",
        business_purpose="Monthly currency exchange rate table",
        primary_key="exchange_rate_id",
        required_columns=["exchange_rate_id", "rate_date", "source_currency", "target_currency", "exchange_rate"],
    ),
    DatasetSpec(
        name="tax_assumptions",
        filename="tax_assumptions.csv",
        business_purpose="Illustrative country tax rates (P03 reference)",
        primary_key="tax_assumption_id",
        required_columns=["tax_assumption_id", "country_id", "illustrative_tax_rate", "valid_from", "valid_to", "assumption_notes"],
    ),
    DatasetSpec(
        name="financial_reference",
        filename="financial_reference.csv",
        business_purpose="Entity-month financial reference ledger (P03 reference)",
        primary_key="financial_reference_id",
        required_columns=[
            "financial_reference_id", "reporting_month", "entity_id", "country_id",
            "scenario_id", "external_revenue", "intercompany_revenue", "external_cogs",
            "intercompany_cogs", "manufacturing_cost_in_cogs", "logistics_expense",
            "customs_expense", "pre_tax_profit", "illustrative_tax_expense",
            "after_tax_profit", "reporting_currency",
        ],
    ),
    DatasetSpec(
        name="consolidated_financial_reference",
        filename="consolidated_financial_reference.csv",
        business_purpose="Group consolidated financial reference by month (P03 reference)",
        primary_key="reporting_month",
        required_columns=[
            "reporting_month", "external_revenue", "group_cogs", "logistics_expense",
            "pre_tax_profit", "illustrative_tax_expense", "after_tax_profit",
        ],
    ),
    DatasetSpec(
        name="intercompany_elimination_reference",
        filename="intercompany_elimination_reference.csv",
        business_purpose="Monthly intercompany elimination reference (P03 reference)",
        primary_key="reporting_month",
        required_columns=[
            "reporting_month", "internal_revenue_eliminated",
            "unrealized_inventory_profit", "local_profit", "group_profit",
        ],
    ),
]

DATASET_SPEC_MAP: Dict[str, DatasetSpec] = {spec.name: spec for spec in DATASET_SPECS}


class Settings(BaseModel):
    """Runtime settings resolved from environment variables."""

    default_dataset: str = os.environ.get("UC02_DEFAULT_DATASET", "demo")
    data_root: Path = Path(
        os.environ.get(
            "UC02_DATA_ROOT",
            str(
                (PROJECT_ROOT / "data" / "processed")
                if (PROJECT_ROOT / "data" / "processed" / "demo").exists()
                else (WORKSPACE_ROOT / "uc02-data-foundation" / "data")
            ),
        )
    ).resolve()
    data_dictionary_path: Path = (
        (PROJECT_ROOT / "docs" / "data_dictionary.md")
        if (PROJECT_ROOT / "docs" / "data_dictionary.md").exists()
        else (WORKSPACE_ROOT / "uc02-data-foundation" / "docs" / "data_dictionary.md")
    ).resolve()
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    cors_origins: List[str] = [
        origin.strip()
        for origin in os.environ.get(
            "UC02_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        ).split(",")
        if origin.strip()
    ] + ([os.environ["RENDER_EXTERNAL_URL"].strip()] if os.environ.get("RENDER_EXTERNAL_URL", "").strip() else [])
    max_trace_nodes: int = int(os.environ.get("UC02_MAX_TRACE_NODES", "500"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
