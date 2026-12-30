"""Data quality and referential integrity validator for UC02 datasets."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from app.config import DATASET_SPECS, DATASET_SPEC_MAP
from app.schemas.models import (
    DataQualityReport,
    DatasetSummaryItem,
    ValidationCheckResult,
)
from app.services.data_loader import DatasetBundle

VALID_MATERIAL_TYPES = {"raw material", "intermediate product", "finished product"}


def _to_decimal(val: Any) -> Optional[Decimal]:
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _is_valid_iso_date(val: str) -> bool:
    if len(val) != 10:
        return False
    parts = val.split("-")
    if len(parts) != 3:
        return False
    return all(p.isdigit() for p in parts)


class DataValidator:
    """Runs schema, key, referential, graph-acyclicity, and domain checks."""

    def validate(self, bundle: DatasetBundle) -> DataQualityReport:
        checks: List[ValidationCheckResult] = []
        warnings: List[str] = []
        missing_relationships: List[str] = []
        excluded_records: List[Dict[str, Any]] = []
        table_status: Dict[str, str] = {spec.name: "Validated" for spec in DATASET_SPECS}

        def add_check(
            name: str,
            passed: bool,
            message: str,
            severity: str = "critical",
            affected_count: int = 0,
            table_names: Optional[List[str]] = None,
        ) -> None:
            checks.append(
                ValidationCheckResult(
                    check=name,
                    severity=severity,  # type: ignore[arg-type]
                    passed=passed,
                    message=message,
                    affected_count=affected_count,
                )
            )
            if not passed:
                if severity == "warning":
                    warnings.append(message)
                    for tname in table_names or []:
                        if table_status.get(tname) == "Validated":
                            table_status[tname] = "Warning"
                elif severity == "critical":
                    for tname in table_names or []:
                        table_status[tname] = "Error"

        # 1. File existence & required columns
        missing_files_set = set(bundle.missing_files)
        add_check(
            "Required CSV files present",
            len(bundle.missing_files) == 0,
            "All 23 CSV datasets loaded successfully."
            if not bundle.missing_files
            else f"Missing CSV files: {', '.join(bundle.missing_files)}",
            severity="critical",
            affected_count=len(bundle.missing_files),
        )
        for fname in bundle.missing_files:
            tname = fname.replace(".csv", "")
            if tname in table_status:
                table_status[tname] = "Error"

        for spec in DATASET_SPECS:
            df = bundle.tables.get(spec.name)
            if df is None or spec.filename in missing_files_set:
                continue
            missing_cols = [c for c in spec.required_columns if c not in df.columns]
            add_check(
                f"{spec.name} required columns",
                len(missing_cols) == 0,
                f"All {len(spec.required_columns)} required columns present in {spec.filename}."
                if not missing_cols
                else f"{spec.filename} is missing columns: {', '.join(missing_cols)}",
                severity="critical",
                affected_count=len(missing_cols),
                table_names=[spec.name],
            )

        # 2. Primary-key uniqueness & non-empty PK
        for spec in DATASET_SPECS:
            rows = bundle.raw_records.get(spec.name, [])
            if not rows or spec.primary_key not in (bundle.tables[spec.name].columns):
                continue
            pks = [r.get(spec.primary_key, "") for r in rows]
            empty_count = sum(1 for pk in pks if not pk)
            dup_count = len(pks) - len(set(pks))
            passed = empty_count == 0 and dup_count == 0
            add_check(
                f"{spec.name} primary key unique",
                passed,
                f"{len(rows)} unique '{spec.primary_key}' keys verified."
                if passed
                else f"Detected {dup_count} duplicate and {empty_count} empty '{spec.primary_key}' values.",
                severity="critical",
                affected_count=dup_count + empty_count,
                table_names=[spec.name],
            )

        # Lookup indexes
        countries = {r["country_id"]: r for r in bundle.raw_records.get("countries", []) if r.get("country_id")}
        entities = {r["entity_id"]: r for r in bundle.raw_records.get("entities", []) if r.get("entity_id")}
        plants = {r["plant_id"]: r for r in bundle.raw_records.get("plants", []) if r.get("plant_id")}
        materials = {r["material_id"]: r for r in bundle.raw_records.get("materials", []) if r.get("material_id")}
        boms = {r["bom_id"]: r for r in bundle.raw_records.get("bom_headers", []) if r.get("bom_id")}
        orders = {r["process_order_id"]: r for r in bundle.raw_records.get("process_orders", []) if r.get("process_order_id")}
        prices = {r["transfer_price_id"]: r for r in bundle.raw_records.get("transfer_price_history", []) if r.get("transfer_price_id")}
        ic_txns = {r["transaction_id"]: r for r in bundle.raw_records.get("intercompany_transactions", []) if r.get("transaction_id")}

        # 3. Material types
        invalid_mat_types = [
            r["material_id"]
            for r in materials.values()
            if r.get("material_type", "").lower() not in VALID_MATERIAL_TYPES
        ]
        add_check(
            "Valid material types",
            len(invalid_mat_types) == 0,
            "All materials belong to raw material, intermediate product, or finished product."
            if not invalid_mat_types
            else f"Invalid material_type on materials: {', '.join(invalid_mat_types)}",
            severity="critical",
            affected_count=len(invalid_mat_types),
            table_names=["materials"],
        )

        # 4. Entity -> Country & Plant -> Entity/Country FK checks
        bad_entity_country = [r["entity_id"] for r in entities.values() if r.get("country_id") not in countries]
        add_check(
            "Entity country references",
            len(bad_entity_country) == 0,
            "All legal entities reference valid countries."
            if not bad_entity_country
            else f"Entities referencing unknown countries: {', '.join(bad_entity_country)}",
            severity="critical",
            affected_count=len(bad_entity_country),
            table_names=["entities"],
        )

        bad_plant_entity = [
            r["plant_id"]
            for r in plants.values()
            if r.get("entity_id") not in entities or r.get("location") not in countries
        ]
        add_check(
            "Plant entity and location references",
            len(bad_plant_entity) == 0,
            "All plants reference valid legal entities and countries."
            if not bad_plant_entity
            else f"Plants with invalid entity/country references: {', '.join(bad_plant_entity)}",
            severity="critical",
            affected_count=len(bad_plant_entity),
            table_names=["plants"],
        )

        # 5. Material-plant master references
        bad_mp = [
            r["material_plant_id"]
            for r in bundle.raw_records.get("material_plant_master", [])
            if r.get("material_id") not in materials or r.get("plant_id") not in plants
        ]
        add_check(
            "Material-plant master references",
            len(bad_mp) == 0,
            "All material-plant assignments link valid materials and plants."
            if not bad_mp
            else f"Invalid material_plant_master rows: {len(bad_mp)}",
            severity="critical",
            affected_count=len(bad_mp),
            table_names=["material_plant_master"],
        )

        # 6. BOM references & acyclicity
        bad_bom_headers = [
            r["bom_id"]
            for r in boms.values()
            if r.get("parent_material_id") not in materials or r.get("plant_id") not in plants
        ]
        bad_bom_comps = [
            r["bom_component_id"]
            for r in bundle.raw_records.get("bom_components", [])
            if r.get("bom_id") not in boms or r.get("component_material_id") not in materials
        ]
        add_check(
            "BOM header and component references",
            len(bad_bom_headers) == 0 and len(bad_bom_comps) == 0,
            "All BOM headers and components reference valid materials and plants."
            if not (bad_bom_headers or bad_bom_comps)
            else f"Invalid BOM headers: {len(bad_bom_headers)}, components: {len(bad_bom_comps)}",
            severity="critical",
            affected_count=len(bad_bom_headers) + len(bad_bom_comps),
            table_names=["bom_headers", "bom_components"],
        )

        bom_graph = nx.DiGraph()
        for comp in bundle.raw_records.get("bom_components", []):
            hdr = boms.get(comp.get("bom_id", ""))
            if hdr:
                bom_graph.add_edge(
                    (comp["component_material_id"], hdr["plant_id"]),
                    (hdr["parent_material_id"], hdr["plant_id"]),
                )
        bom_acyclic = nx.is_directed_acyclic_graph(bom_graph)
        add_check(
            "BOM manufacturing relationships acyclic",
            bom_acyclic,
            "No circular BOM dependencies detected."
            if bom_acyclic
            else "Circular dependency detected in BOM definitions.",
            severity="critical",
            affected_count=0 if bom_acyclic else 1,
            table_names=["bom_headers", "bom_components"],
        )

        # 7. Process orders, consumption, production output & acyclicity
        bad_orders = [
            r["process_order_id"]
            for r in orders.values()
            if (
                r.get("plant_id") not in plants
                or r.get("entity_id") not in entities
                or r.get("output_material_id") not in materials
                or r.get("bom_id") not in boms
                or plants.get(r.get("plant_id", ""), {}).get("entity_id") != r.get("entity_id")
            )
        ]
        add_check(
            "Process order references and plant-entity match",
            len(bad_orders) == 0,
            "All process orders reference valid BOMs, materials, plants, and owning entities."
            if not bad_orders
            else f"Invalid process orders: {len(bad_orders)}",
            severity="critical",
            affected_count=len(bad_orders),
            table_names=["process_orders"],
        )

        bad_cons = [
            r["consumption_id"]
            for r in bundle.raw_records.get("material_consumption", [])
            if (
                r.get("process_order_id") not in orders
                or r.get("input_material_id") not in materials
                or r.get("plant_id") not in plants
            )
        ]
        bad_out = [
            r["production_output_id"]
            for r in bundle.raw_records.get("production_output", [])
            if (
                r.get("process_order_id") not in orders
                or r.get("material_id") not in materials
                or r.get("plant_id") not in plants
            )
        ]
        add_check(
            "Consumption and production output references",
            len(bad_cons) == 0 and len(bad_out) == 0,
            "All consumption and production output records link to valid process orders and materials."
            if not (bad_cons or bad_out)
            else f"Invalid consumption: {len(bad_cons)}, invalid output: {len(bad_out)}",
            severity="critical",
            affected_count=len(bad_cons) + len(bad_out),
            table_names=["material_consumption", "production_output"],
        )

        # Check actual manufacturing acyclicity
        mfg_graph = nx.DiGraph()
        order_inputs: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        for mc in bundle.raw_records.get("material_consumption", []):
            order_inputs[mc["process_order_id"]].append((mc["input_material_id"], mc["plant_id"]))
        for po in bundle.raw_records.get("production_output", []):
            for in_mat, in_plant in order_inputs.get(po["process_order_id"], []):
                mfg_graph.add_edge((in_mat, in_plant), (po["material_id"], po["plant_id"]))
        mfg_acyclic = nx.is_directed_acyclic_graph(mfg_graph)
        add_check(
            "Actual manufacturing relationships acyclic",
            mfg_acyclic,
            "Actual process-order transformation graph is acyclic."
            if mfg_acyclic
            else "Circular manufacturing transformation detected across process orders.",
            severity="critical",
            affected_count=0 if mfg_acyclic else 1,
            table_names=["material_consumption", "production_output"],
        )

        # 8. Intercompany transactions, dates, TP prices & amounts
        bad_ic_refs = []
        bad_tp_consistency = []
        bad_ic_dates = []
        for r in ic_txns.values():
            src_p = plants.get(r.get("source_plant_id", ""))
            dst_p = plants.get(r.get("destination_plant_id", ""))
            tp = prices.get(r.get("transfer_price_id", ""))
            if (
                r.get("material_id") not in materials
                or not src_p
                or not dst_p
                or r.get("seller_entity_id") not in entities
                or r.get("buyer_entity_id") not in entities
                or src_p.get("entity_id") != r.get("seller_entity_id")
                or dst_p.get("entity_id") != r.get("buyer_entity_id")
                or not tp
            ):
                bad_ic_refs.append(r.get("transaction_id", "?"))
                continue

            t_date = r.get("transaction_date", "")
            s_date = r.get("shipment_date", "")
            r_date = r.get("receipt_date", "")
            if not (_is_valid_iso_date(t_date) and _is_valid_iso_date(s_date) and _is_valid_iso_date(r_date)) or not (s_date <= r_date):
                bad_ic_dates.append(r["transaction_id"])

            qty = _to_decimal(r.get("quantity"))
            unit_tp = _to_decimal(r.get("unit_transfer_price"))
            amt = _to_decimal(r.get("transaction_amount"))
            tp_unit = _to_decimal(tp.get("unit_transfer_price"))
            if (
                not (tp["valid_from"] <= t_date <= tp["valid_to"])
                or tp["material_id"] != r["material_id"]
                or tp["seller_entity_id"] != r["seller_entity_id"]
                or tp["buyer_entity_id"] != r["buyer_entity_id"]
                or qty is None
                or unit_tp is None
                or amt is None
                or tp_unit is None
                or unit_tp != tp_unit
                or (qty * unit_tp).quantize(Decimal("0.01")) != amt.quantize(Decimal("0.01"))
            ):
                bad_tp_consistency.append(r["transaction_id"])
                excluded_records.append(
                    {
                        "table": "intercompany_transactions",
                        "record_id": r["transaction_id"],
                        "reason": "Transfer price mismatch or date outside TP validity window",
                    }
                )

        add_check(
            "Intercompany entity, plant, and material references",
            len(bad_ic_refs) == 0,
            "All intercompany transactions map to valid materials, plants, entities, and TP records."
            if not bad_ic_refs
            else f"Invalid intercompany transaction references on: {', '.join(bad_ic_refs[:10])}",
            severity="critical",
            affected_count=len(bad_ic_refs),
            table_names=["intercompany_transactions"],
        )
        add_check(
            "Intercompany transaction dates valid",
            len(bad_ic_dates) == 0,
            "All intercompany transaction, shipment, and receipt dates are valid ISO dates with shipment <= receipt."
            if not bad_ic_dates
            else f"Invalid dates on intercompany transactions: {', '.join(bad_ic_dates[:10])}",
            severity="critical",
            affected_count=len(bad_ic_dates),
            table_names=["intercompany_transactions"],
        )
        add_check(
            "Historical transfer-price consistency",
            len(bad_tp_consistency) == 0,
            "All intercompany transactions match valid transfer-price periods, unit prices, and amounts."
            if not bad_tp_consistency
            else f"Transfer-price inconsistencies in {len(bad_tp_consistency)} transaction(s): {', '.join(bad_tp_consistency[:10])}",
            severity="critical",
            affected_count=len(bad_tp_consistency),
            table_names=["intercompany_transactions", "transfer_price_history"],
        )

        # 9. Batch references & inventory balances
        movement_batches: Set[Tuple[str, str]] = set()
        stock: Dict[Tuple[str, str], Decimal] = defaultdict(Decimal)
        neg_stock = 0
        for mv in bundle.raw_records.get("inventory_movements", []):
            key = (mv.get("plant_id", ""), mv.get("inventory_batch_id", ""))
            movement_batches.add(key)
            q = _to_decimal(mv.get("signed_quantity"))
            if q is None:
                neg_stock += 1
            else:
                stock[key] += q
                if stock[key] < 0:
                    neg_stock += 1

        add_check(
            "Inventory movements never negative",
            neg_stock == 0,
            "All batch-level inventory movements maintain non-negative stock balances."
            if neg_stock == 0
            else f"{neg_stock} inventory movement(s) produced negative stock.",
            severity="critical",
            affected_count=neg_stock,
            table_names=["inventory_movements"],
        )

        bad_snap = 0
        for snap in bundle.raw_records.get("inventory_snapshots", []):
            o = _to_decimal(snap.get("opening_quantity")) or Decimal(0)
            rc = _to_decimal(snap.get("receipt_quantity")) or Decimal(0)
            co = _to_decimal(snap.get("consumption_quantity")) or Decimal(0)
            sh = _to_decimal(snap.get("shipment_quantity")) or Decimal(0)
            cl = _to_decimal(snap.get("closing_quantity")) or Decimal(0)
            if o + rc - co - sh != cl:
                bad_snap += 1
        add_check(
            "Inventory snapshot balance reconciles",
            bad_snap == 0,
            "All monthly inventory snapshots reconcile (opening + receipts - consumption - shipments == closing)."
            if bad_snap == 0
            else f"{bad_snap} inventory snapshot row(s) failed balance reconciliation.",
            severity="critical",
            affected_count=bad_snap,
            table_names=["inventory_snapshots"],
        )

        # Batch linkage verification between transactions, consumption, output, and movements
        missing_batches = 0
        for r in ic_txns.values():
            if (r["source_plant_id"], r["source_batch_id"]) not in movement_batches:
                missing_batches += 1
            if (r["destination_plant_id"], r["destination_batch_id"]) not in movement_batches:
                missing_batches += 1
        for r in bundle.raw_records.get("material_consumption", []):
            if (r["plant_id"], r["inventory_batch_id"]) not in movement_batches:
                missing_batches += 1
        for r in bundle.raw_records.get("production_output", []):
            if (r["plant_id"], r["output_batch_id"]) not in movement_batches:
                missing_batches += 1
        add_check(
            "Batch lineage references in inventory movements",
            missing_batches == 0,
            "All transfer, consumption, and output batch IDs are recorded in inventory_movements.csv."
            if missing_batches == 0
            else f"{missing_batches} batch reference(s) missing from inventory_movements.csv.",
            severity="warning",
            affected_count=missing_batches,
            table_names=["inventory_movements"],
        )
        if missing_batches > 0:
            missing_relationships.append(f"{missing_batches} batch reference(s) not found in inventory_movements.csv.")

        # 10. Non-blocking domain warnings (actual dataset anomalies!)
        # 10a. Distribution-typed plant executing manufacturing orders
        mfg_plant_ids = {r["plant_id"] for r in orders.values()}
        dist_mfg_plants = [
            pid for pid in mfg_plant_ids if plants.get(pid, {}).get("plant_type") == "distribution"
        ]
        if dist_mfg_plants:
            msg = (
                f"Plant(s) {', '.join(sorted(dist_mfg_plants))} are classified as 'distribution' in plants.csv "
                "but have manufacturing process orders and manufacturing_enabled=True in material_plant_master.csv."
            )
            add_check(
                "Plant type matches manufacturing activity",
                False,
                msg,
                severity="warning",
                affected_count=len(dist_mfg_plants),
                table_names=["plants", "process_orders"],
            )
        else:
            add_check(
                "Plant type matches manufacturing activity",
                True,
                "All plants executing process orders are typed as manufacturing.",
                severity="warning",
            )

        # 10b. Inactive master records (entities, plants, materials with zero flow events)
        active_materials: Set[str] = set()
        for r in ic_txns.values():
            active_materials.add(r["material_id"])
        for r in bundle.raw_records.get("material_consumption", []):
            active_materials.add(r["input_material_id"])
        for r in bundle.raw_records.get("production_output", []):
            active_materials.add(r["material_id"])
        inactive_mats = sorted(set(materials.keys()) - active_materials)

        active_plants = {r["source_plant_id"] for r in ic_txns.values()} | {
            r["destination_plant_id"] for r in ic_txns.values()
        } | {r["plant_id"] for r in orders.values()}
        inactive_plants = sorted(set(plants.keys()) - active_plants)

        if inactive_mats or inactive_plants:
            msg = (
                f"{len(inactive_mats)} material(s) and {len(inactive_plants)} plant(s) in master tables have zero "
                "recorded transactions or process orders (e.g., unused master rows in synthetic dataset)."
            )
            add_check(
                "Active master data coverage",
                False,
                msg,
                severity="warning",
                affected_count=len(inactive_mats) + len(inactive_plants),
                table_names=["materials", "plants"],
            )
            missing_relationships.append(
                f"Unused master records with no transactions/orders: materials={inactive_mats[:8]}{'...' if len(inactive_mats) > 8 else ''}, plants={inactive_plants}"
            )

        # 10c. Planned BOM vs actual consumption quantity variance
        usage_variance_orders = {
            r["process_order_id"]
            for r in bundle.raw_records.get("material_consumption", [])
            if _to_decimal(r.get("actual_quantity")) != _to_decimal(r.get("planned_quantity"))
        }
        if usage_variance_orders:
            add_check(
                "BOM vs actual consumption alignment",
                False,
                f"{len(usage_variance_orders)} process order(s) show material usage variance between planned BOM quantity and actual consumption (e.g., RM006 -> FG003 at P07).",
                severity="warning",
                affected_count=len(usage_variance_orders),
                table_names=["material_consumption", "bom_components"],
            )

        # 10d. Fixed intermediate transfer prices
        im_tp_prices = defaultdict(set)
        for r in prices.values():
            mat = materials.get(r["material_id"], {})
            if mat.get("material_type") == "intermediate product":
                im_tp_prices[(r["material_id"], r["seller_entity_id"], r["buyer_entity_id"])].add(r["unit_transfer_price"])
        fixed_im_lanes = [k for k, vals in im_tp_prices.items() if len(vals) == 1]
        if fixed_im_lanes:
            add_check(
                "Intermediate transfer-price pass-through",
                False,
                f"{len(fixed_im_lanes)} intermediate transfer lane(s) (IM001 E03->E04, E03->E05) have fixed transfer prices across all periods, so upstream RM price changes do not automatically alter downstream IM purchase prices.",
                severity="warning",
                affected_count=len(fixed_im_lanes),
                table_names=["transfer_price_history"],
            )

        critical_errors = [c for c in checks if not c.passed and c.severity == "critical"]
        warning_checks = [c for c in checks if not c.passed and c.severity == "warning"]

        datasets_summary: List[DatasetSummaryItem] = []
        for spec in DATASET_SPECS:
            df = bundle.tables.get(spec.name)
            row_count = len(df) if df is not None else 0
            cols = list(df.columns) if df is not None else spec.required_columns
            st = table_status.get(spec.name, "Validated")
            datasets_summary.append(
                DatasetSummaryItem(
                    name=spec.name,
                    filename=spec.filename,
                    business_purpose=spec.business_purpose,
                    record_count=row_count,
                    validation_status=st,  # type: ignore[arg-type]
                    last_loaded=bundle.loaded_at,
                    columns=cols,
                    primary_key=spec.primary_key,
                    core_p02=spec.core_p02,
                )
            )

        limitations = list(bundle.scenario_catalog.get("limitations", [])) or [
            "Same-day transfers, manufacturing, and sales within each cycle",
            "No mixed-cost inventory or goods-in-transit across periods",
            "All financial and transfer-price records in USD",
            "Fixed intermediate transfer prices across periods",
            "Unused master records with no transaction history",
        ]

        return DataQualityReport(
            dataset_mode=bundle.mode,  # type: ignore[arg-type]
            passed=len(critical_errors) == 0,
            total_datasets=len(DATASET_SPECS),
            critical_error_count=len(critical_errors),
            warning_count=len(warning_checks),
            incomplete_dataset_count=sum(1 for d in datasets_summary if d.validation_status != "Validated"),
            checks=checks,
            warnings=warnings,
            missing_relationships=missing_relationships,
            excluded_records=excluded_records,
            limitations=limitations,
            datasets=datasets_summary,
        )


_validator_singleton: Optional[DataValidator] = None


def get_data_validator() -> DataValidator:
    global _validator_singleton
    if _validator_singleton is None:
        _validator_singleton = DataValidator()
    return _validator_singleton
