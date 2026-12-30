"""State 2 Enterprise /api/v1/* FastAPI Router integrating C1-C8 engines, RBAC, and Explainability."""
from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth.rbac import (
    ActorContext,
    VALID_ROLES,
    enforce_country_scope,
    enforce_entity_scope,
    enforce_plant_scope,
    filter_scoped_rows,
    get_actor_context,
    require_any_permission,
    require_permission,
)
from app.core.decimal_utils import build_financial_metric
from app.db.state2_db import get_db_connection
from app.domains.finance.scope import financial_scope, restricted
from app.domains.finance.country_engine import (
    compute_bilateral_tp_profit_shift,
    compute_country_profitability_bridge,
)
from app.domains.finance.variance_engine import (
    compute_period_manufacturing_variance,
    decompose_cost_vs_markup,
    split_price_vs_usage_variance,
)
from app.domains.ingestion.service import (
    evaluate_invalid_fixtures,
    get_data_quality_dashboard,
    ingest_dataset_snapshot,
    resolve_quarantine_row,
)
from app.domains.inventory.service import (
    allocate_inventory_layers,
    compute_git_unreceived,
    get_inventory_intelligence,
    split_pnl_vs_closing_stock,
)
from app.domains.lineage.service import explode_bom, trace_batch_genealogy, trace_product_flow
from app.domains.master.service import (
    get_intercompany_intelligence,
    isolate_affected_transactions,
    propose_tp_rule,
    resolve_tp_rule_precedence,
    review_tp_rule,
)
from app.domains.normalization.cogs_engine import (
    compute_cogs_normalization,
    compute_phase1_acc,
    evaluate_phase_transition,
)
from app.domains.orchestration.service import (
    approve_close_run,
    create_exception,
    execute_close_run,
    get_audit_trail,
    get_close_run,
    list_close_runs,
    list_exceptions,
    resolve_exception,
)
from app.domains.planning.service import (
    compare_state3_routes,
    get_policies,
    get_state3_planning_overview,
    update_policy,
)
from app.domains.reporting.service import (
    answer_grounded_query,
    generate_export_bytes,
    get_metric_explainability,
    get_semantic_glossary,
)
from app.jobs.worker import cancel_job, get_job_status, get_redis_status

v1_router = APIRouter(prefix="/api/v1", tags=["state2-enterprise-v1"])


class IngestSnapshotRequest(BaseModel):
    dataset_name: str
    csv_content: Optional[str] = None
    rows: Optional[List[Dict[str, Any]]] = None
    import_mode: str = "incremental"
    is_late_arriving: bool = False
    parent_snapshot_id: Optional[str] = None
    source_system: str = "CSV_UPLOAD"


class ProposeRuleRequest(BaseModel):
    precedence_level: int = Field(ge=1, le=3)
    material_id: Optional[str] = None
    material_group: Optional[str] = None
    supplying_entity: str
    receiving_entity: str
    supplying_plant: str
    receiving_plant: str
    markup_pct: str
    unit_price: str
    effective_from: str
    effective_to: str


class ReviewRuleRequest(BaseModel):
    decision: str
    reason: str = ""


class ResolvePrecedenceRequest(BaseModel):
    material_id: str
    material_group: Optional[str] = None
    supplying_entity: str
    receiving_entity: str
    as_of_date: str


class IsolateAffectedRequest(BaseModel):
    revised_seller_entity: str
    material_id: str
    revised_markup_version_id: str = ""


class TraceRequest(BaseModel):
    material_id: str
    plant_id: Optional[str] = None
    direction: str = "forward"
    period: Optional[str] = None
    relationship_mode: str = "ALL"
    max_depth: int = 8
    max_nodes: int = 250
    markup_version_id: Optional[str] = None


class BomExplodeRequest(BaseModel):
    parent_ipc: str
    plant_id: str
    target_qty: str = "1"
    target_uom: str = "KG"
    max_depth: int = 8


class DecomposeRequest(BaseModel):
    c0: str
    m0: str
    c1: str
    m1: str
    qty: str = "1"
    mode: str = "cost_first"


class PriceUsageSplitRequest(BaseModel):
    planned_qty: str
    actual_qty: str
    std_unit_cost: str
    actual_unit_cost: str
    basis: str = "actual_qty"


class Phase1Request(BaseModel):
    acc_post: str
    acc_pre: str
    sales_volume: str
    acc_uom: str = "KG"
    sales_uom: str = "KG"
    uom_factor: str = "1"


class PhaseTransitionRequest(BaseModel):
    old_stock_share: str
    turnover_days: str = "28"
    threshold_old_share: str = "0.15"


class InventoryAllocateRequest(BaseModel):
    layers: List[Dict[str, Any]]
    consumed_qty: str
    baseline_unit_price: str
    method: str = "FIFO"


class GitCheckRequest(BaseModel):
    shipped_qty: str
    received_qty: str
    unit_tp_premium: str = "0"


class PnlSplitRequest(BaseModel):
    received_qty: str
    sold_qty: str
    unit_tp_premium: str


class BilateralCheckRequest(BaseModel):
    supplying_entity: str
    receiving_entity: str
    supplying_reported_profit: str
    receiving_reported_profit: str
    tp_shift_amount: str


class ExecuteCloseRunRequest(BaseModel):
    period: str = "2025-12"
    run_mode: str = "PRELIMINARY"
    decomposition_mode: str = "cost_first"
    variance_basis: str = "actual_qty"
    inventory_method: str = "FIFO"
    tp_event_id: Optional[str] = None
    sync: bool = True


class CreateExceptionRequest(BaseModel):
    period: str
    category: str
    severity: str = "HIGH"
    title: str
    detail: str
    owner_role: str = "Finance Analyst"
    run_id: Optional[str] = None


class ResolveExceptionRequest(BaseModel):
    resolution_note: str


class EscalateExceptionRequest(BaseModel):
    responsible_team: str
    request_type: str = "AWAITING_CLARIFICATION"
    message: str
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class ExceptionResponseRequest(BaseModel):
    action_kind: str
    note: str
    new_owner_team: Optional[str] = None
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class VerifyResolveExceptionRequest(BaseModel):
    mode: str = "VERIFY_RECALCULATE"
    corrective_action: str
    confirmed_root_cause: Optional[str] = None
    disposition_reason: Optional[str] = None
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class ReopenExceptionRequest(BaseModel):
    reason: str
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class ReportsSubmitRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"
    submission_note: str = ""
    parent_submission_id: Optional[str] = None


class ComponentReviewDecision(BaseModel):
    component_key: str
    status: str = "ACCEPTED"
    comment_text: str = ""


class ReportsReviewRequest(BaseModel):
    decision: str
    feedback: str = ""
    component_decisions: Optional[List[ComponentReviewDecision]] = None


class AssistantQueryRequest(BaseModel):
    question: str
    period: str = "2025-12"
    run_id: Optional[str] = None


class PolicyUpdateRequest(BaseModel):
    policy_key: str
    policy_value: str
    policy_version: str = "TP-POL-2025.02"


class CompareRoutesRequest(BaseModel):
    routes: List[Dict[str, Any]]


@v1_router.get("/health")
def v1_health() -> Dict[str, Any]:
    conn = get_db_connection()
    try:
        table_cnt = conn.execute("SELECT COUNT(*) FROM _meta_tables").fetchone()[0]
    finally:
        conn.close()
    return {
        "status": "ok",
        "api_version": "v1",
        "canonical_tables": table_cnt,
        "worker": get_redis_status(),
        "rbac_roles": list(VALID_ROLES),
    }


@v1_router.get("/command-centre")
def v1_command_centre(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    variance_basis: str = Query(default="actual_qty"),
    decomposition_mode: str = Query(default="cost_first"),
    inventory_method: str = Query(default="FIFO"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    require_any_permission(
        actor,
        "executive.overview.read",
        "financial.normalization.read",
        "financial.country_performance.read",
        "audit.financial_evidence.read",
    )
    dq = get_data_quality_dashboard()
    scope = financial_scope(actor)
    var_res = compute_period_manufacturing_variance(
        period=period, run_id=run_id, variance_basis=variance_basis, decomposition_mode=decomposition_mode, scope=scope, persist=False
    )
    cogs_res = compute_cogs_normalization(period=period, run_id=run_id, scope=scope, persist=False)
    inv_res = get_inventory_intelligence(period=period, run_id=run_id, method=inventory_method, scope=scope, persist=False)
    ctry_res = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False)
    scoped_countries = filter_scoped_rows(actor, ctry_res["country_rows"])
    runs = list_close_runs(period=period)
    exc = list_exceptions(period=period, actor=actor)
    conn = get_db_connection()
    try:
        mat_dist_rows = conn.execute(
            "SELECT material_type, COUNT(DISTINCT ipc) AS cnt FROM D15_material_plant_master GROUP BY material_type"
        ).fetchall()
        mat_dist = {r["material_type"]: int(r["cnt"]) for r in mat_dist_rows}
        country_links = [
            {"from": r[0], "to": r[1]}
            for r in conn.execute(
                """
                SELECT DISTINCT o1.country, o2.country
                FROM D13_intercompany_bill_line b
                JOIN D16_organization_master o1 ON o1.plant_id = b.seller_plant
                JOIN D16_organization_master o2 ON o2.plant_id = b.buyer_plant
                """
            ).fetchall()
        ]
        country_nodes = [
            {"country": r["country"], "role": r["entity_role"]}
            for r in conn.execute(
                "SELECT country, MIN(entity_role) AS entity_role FROM D16_organization_master GROUP BY country ORDER BY country"
            ).fetchall()
        ]
    finally:
        conn.close()
    return {
        "period": period,
        "actor": {
            "user_id": actor.user_id,
            "role": actor.role,
            "persona_key": actor.persona_key,
            "countries": list(actor.allowed_countries),
        },
        "correlation_id": actor.correlation_id,
        "kpis": {
            "total_variance": build_financial_metric(
                amount=var_res["computed_total_variance"],
                calculation_method=f"variance:{variance_basis}",
                period=period,
                source_references=var_res["source_references"],
                run_id=var_res["run_id"],
                correlation_id=actor.correlation_id,
            ),
            "cogs_normalization": build_financial_metric(
                amount=cogs_res["selected_cogs_normalization"],
                calculation_method="cogs:two_phase",
                period=period,
                source_references=["D03", "D07", "X_batch_tp_cost_slice"],
                run_id=cogs_res["run_id"],
                correlation_id=actor.correlation_id,
            ),
            "soh_tp_reserve": build_financial_metric(
                amount=inv_res["soh_tp_premium_reserve"],
                quantity=inv_res["soh_total_qty"],
                calculation_method=f"inventory:{inventory_method}",
                period=period,
                source_references=["D08_stock_on_hand", "X_batch_tp_cost_slice"],
                run_id=inv_res["run_id"],
                correlation_id=actor.correlation_id,
            ),
            "net_tp_elimination": build_financial_metric(
                amount=ctry_res["group_totals"]["net_tp_adjustment"],
                calculation_method="country:net_to_zero_elimination",
                period=period,
                source_references=["D23_financial_reporting", "D13_intercompany_bill_line", "D25_entity_margin_policy"],
                run_id=ctry_res["run_id"],
                correlation_id=actor.correlation_id,
            ),
        },
        "readiness": {
            "total_tables": dq["total_tables"],
            "total_canonical_rows": dq["total_canonical_rows"],
            "critical_blocking": dq["critical_blocking"],
            "unresolved_critical_count": dq["unresolved_critical_count"],
        },
        "gl_reconciled": var_res["gl_reconciled"],
        "net_to_zero_verified": ctry_res["group_totals"]["net_to_zero_verified"],
        "open_exceptions_count": sum(1 for e in exc if e["status"] == "OPEN"),
        "latest_runs": runs["runs"][:5],
        "country_summary": scoped_countries,
        "group_totals": ctry_res["group_totals"],
        "material_distribution": {
            "total_unique_materials": sum(mat_dist.values()),
            "raw_materials": mat_dist.get("RM", 0),
            "intermediate_products": mat_dist.get("SEMI", 0),
            "finished_products": mat_dist.get("FG", 0),
        },
        "network_overview": {
            "country_count": len(country_nodes),
            "countries": country_nodes,
            "links": country_links,
        },
    }


@v1_router.get("/ingestion/dashboard")
def v1_ingestion_dashboard(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "data.dataset.read", "data.quality.manage", "executive.overview.read")
    return get_data_quality_dashboard()


@v1_router.post("/ingestion/import")
def v1_ingestion_import(req: IngestSnapshotRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "data.dataset.upload")
    return ingest_dataset_snapshot(
        dataset_name=req.dataset_name,
        csv_content=req.csv_content,
        rows=req.rows,
        import_mode=req.import_mode,
        is_late_arriving=req.is_late_arriving,
        parent_snapshot_id=req.parent_snapshot_id,
        source_system=req.source_system,
        actor_id=actor.user_id,
    )


@v1_router.post("/ingestion/quarantine/{quarantine_id}/resolve")
def v1_resolve_quarantine(quarantine_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "data.quality.manage")
    return resolve_quarantine_row(quarantine_id=quarantine_id, actor_id=actor.user_id)


@v1_router.get("/ingestion/invalid-fixtures")
def v1_invalid_fixtures(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "data.dataset.read", "data.quality.manage", "data.pipeline.execute")
    return evaluate_invalid_fixtures()


@v1_router.get("/master/materials")
def v1_master_materials(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    """List distinct active and catalog materials from D15_material_plant_master within caller plant/entity scope."""
    require_any_permission(actor, "traceability.graph.explore", "traceability.material.read", "tax.policy.read", "financial.normalization.read", "data.dataset.read")
    conn = get_db_connection()
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ipc, material_description, material_type, plant_id, base_uom, batch_managed
                FROM D15_material_plant_master
                ORDER BY CASE material_type WHEN 'RM' THEN 1 WHEN 'SEMI' THEN 2 WHEN 'IM' THEN 2 ELSE 3 END, ipc, plant_id
                """
            ).fetchall()
        ]
    finally:
        conn.close()
    if restricted(actor):
        rows = filter_scoped_rows(actor, rows)
    by_ipc: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        ent = by_ipc.setdefault(
            r["ipc"],
            {
                "ipc": r["ipc"],
                "material_description": r["material_description"],
                "material_type": r["material_type"],
                "base_uom": r["base_uom"],
                "plants": [],
            },
        )
        if r["plant_id"] not in ent["plants"]:
            ent["plants"].append(r["plant_id"])
    return {"total_materials": len(by_ipc), "materials": list(by_ipc.values())}


@v1_router.get("/master/intercompany")
def v1_master_intercompany(
    period: Optional[str] = Query(default=None),
    material_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    require_any_permission(actor, "tax.policy.read", "financial.normalization.read", "traceability.material.read", "data.dataset.read")
    res = get_intercompany_intelligence(period=period, material_id=material_id)
    res["detected_changes"] = filter_scoped_rows(actor, res.get("detected_changes", []))
    res["intercompany_lanes"] = filter_scoped_rows(actor, res.get("intercompany_lanes", []))
    return res


@v1_router.post("/master/rules")
def v1_propose_rule(req: ProposeRuleRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "tax.policy.propose")
    enforce_entity_scope(actor, req.receiving_entity)
    try:
        return propose_tp_rule(**req.model_dump(), submitted_by=actor.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@v1_router.post("/master/rules/{rule_id}/review")
def v1_review_rule(rule_id: str, req: ReviewRuleRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "tax.policy.approve")
    try:
        return review_tp_rule(rule_id=rule_id, decision=req.decision, approver_id=actor.user_id, reason=req.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@v1_router.post("/master/resolve-precedence")
def v1_resolve_precedence(req: ResolvePrecedenceRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "tax.policy.read", "financial.normalization.read")
    return resolve_tp_rule_precedence(**req.model_dump())


@v1_router.post("/master/isolate-affected")
def v1_isolate_affected(req: IsolateAffectedRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "tax.policy.read", "traceability.graph.explore", "financial.normalization.read")
    res = isolate_affected_transactions(**req.model_dump())
    if restricted(actor):
        for key in ("affected_transactions", "affected_lines", "downstream_impacts", "bill_lines"):
            if isinstance(res.get(key), list):
                res[key] = filter_scoped_rows(actor, res[key])
        if not actor.is_entity_allowed(req.revised_seller_entity) and not any(
            res.get(k) for k in ("affected_transactions", "affected_lines", "downstream_impacts", "bill_lines")
        ):
            raise HTTPException(
                status_code=403,
                detail=f"Data scope violation: user '{actor.user_id}' cannot isolate entity '{req.revised_seller_entity}'.",
            )
    return res


@v1_router.post("/lineage/trace")
def v1_lineage_trace(req: TraceRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "traceability.graph.explore", "traceability.material.read", "data.graph.diagnostics")
    enforce_plant_scope(actor, req.plant_id)
    try:
        res = trace_product_flow(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if restricted(actor) and isinstance(res.get("edges"), list):
        # Mask monetary unit prices on legs where neither endpoint belongs to actor's authorized plants/entities
        allowed_p = {p.upper() for p in actor.allowed_plants}
        allowed_e = {e.upper() for e in actor.allowed_entities}
        scoped_nodes = [
            n for n in res.get("nodes", [])
            if str(n.get("plant_id", "")).upper() in allowed_p or str(n.get("entity_id", "")).upper() in allowed_e
        ]
        if res.get("nodes") and not scoped_nodes:
            raise HTTPException(
                status_code=403,
                detail=f"Data scope violation: traced flow for '{req.material_id}' has no nodes inside authorized plants {list(actor.allowed_plants)}.",
            )
        scoped_node_ids = {n.get("id") for n in scoped_nodes}
        for edge in res.get("edges", []):
            if edge.get("source") not in scoped_node_ids and edge.get("target") not in scoped_node_ids:
                if "unit_price" in edge:
                    edge["unit_price"] = "[REDACTED_OUT_OF_SCOPE]"
        res["scope_enforced"] = True
    return res


@v1_router.post("/lineage/bom-explode")
def v1_bom_explode(req: BomExplodeRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "traceability.graph.explore", "traceability.material.read", "manufacturing.variance.read")
    enforce_plant_scope(actor, req.plant_id)
    try:
        return explode_bom(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/lineage/batch/{batch_id}")
def v1_batch_genealogy(batch_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "traceability.evidence.read", "traceability.graph.explore", "audit.financial_evidence.read")
    res = trace_batch_genealogy(batch_id=batch_id)
    if restricted(actor):
        master = res.get("batch_master")
        if master:
            if master.get("plant_id"):
                enforce_plant_scope(actor, str(master["plant_id"]))
            if master.get("entity_id"):
                enforce_entity_scope(actor, str(master["entity_id"]))
        for k in ("upstream_batches", "downstream_batches", "tp_cost_slices"):
            if isinstance(res.get(k), list):
                res[k] = filter_scoped_rows(actor, res[k])
    return res


@v1_router.get("/variance/summary")
def v1_variance_summary(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    variance_basis: str = Query(default="actual_qty"),
    decomposition_mode: str = Query(default="cost_first"),
    entity_id: Optional[str] = Query(default=None),
    plant_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
    include_evidence: bool = False,
) -> Dict[str, Any]:
    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    enforce_entity_scope(actor, entity_id)
    enforce_plant_scope(actor, plant_id)
    enforce_country_scope(actor, country)
    res = compute_period_manufacturing_variance(
        scope=financial_scope(actor, country, entity_id, plant_id),
        period=period,
        run_id=run_id,
        variance_basis=variance_basis,
        decomposition_mode=decomposition_mode,
        entity_id=entity_id,
        plant_id=plant_id,
        persist=False,
        include_evidence=include_evidence,
    )
    scoped_lines = filter_scoped_rows(actor, res.get("order_lines", []))
    res["total_order_lines"] = len(scoped_lines)
    res["order_lines"] = scoped_lines[offset : offset + limit]
    return res


@v1_router.post("/variance/decompose")
def v1_variance_decompose(req: DecomposeRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read", "financial.normalization.calculate")
    return decompose_cost_vs_markup(**req.model_dump())


@v1_router.post("/variance/price-usage-split")
def v1_price_usage_split(req: PriceUsageSplitRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read", "financial.normalization.calculate")
    return split_price_vs_usage_variance(**req.model_dump())


@v1_router.get("/cogs/summary")
def v1_cogs_summary(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    phase_override: Optional[str] = Query(default=None),
    entity_id: Optional[str] = Query(default=None),
    plant_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.read")
    enforce_entity_scope(actor, entity_id)
    enforce_plant_scope(actor, plant_id)
    enforce_country_scope(actor, country)
    res = compute_cogs_normalization(
        scope=financial_scope(actor, country, entity_id, plant_id),
        period=period,
        run_id=run_id,
        phase_override=phase_override,
        entity_id=entity_id,
        plant_id=plant_id,
        persist=False,
    )
    scoped_lines = filter_scoped_rows(actor, res.get("lines", []))
    res["total_lines"] = len(scoped_lines)
    res["lines"] = scoped_lines[offset : offset + limit]
    return res


@v1_router.post("/cogs/phase1")
def v1_cogs_phase1(req: Phase1Request, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.read")
    try:
        return compute_phase1_acc(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/cogs/phase-transition")
def v1_phase_transition(req: PhaseTransitionRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.read")
    return evaluate_phase_transition(**req.model_dump())


@v1_router.get("/inventory/summary")
def v1_inventory_summary(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    method: str = Query(default="FIFO"),
    entity_id: Optional[str] = Query(default=None),
    plant_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
    include_evidence: bool = False,
) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.read")
    enforce_entity_scope(actor, entity_id)
    enforce_plant_scope(actor, plant_id)
    enforce_country_scope(actor, country)
    res = get_inventory_intelligence(
        scope=financial_scope(actor, country, entity_id, plant_id),
        period=period,
        run_id=run_id,
        method=method,
        entity_id=entity_id,
        plant_id=plant_id,
        persist=False,
        include_evidence=include_evidence and actor.has_permission("financial.normalization.read"),
    )
    scoped_soh = filter_scoped_rows(actor, res.get("soh_layers", []))
    # Field-level redaction when actor has operational/supply-chain view without full country P&L authority
    can_view_monetary_profit = actor.has_permission("financial.country_performance.read") or actor.has_permission("financial.normalization.calculate")
    if not can_view_monetary_profit and actor.persona_key == "supply_chain":
        redacted_layers = []
        for row in scoped_soh:
            r_copy = dict(row)
            r_copy["monetary_redacted"] = True
            redacted_layers.append(r_copy)
        scoped_soh = redacted_layers
    res["total_soh_layers"] = len(scoped_soh)
    res["soh_layers"] = scoped_soh[offset : offset + limit]
    res["git_lines"] = res["git_shipments"]
    return res


@v1_router.post("/inventory/allocate")
def v1_inventory_allocate(req: InventoryAllocateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "financial.normalization.calculate")
    try:
        return allocate_inventory_layers(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/inventory/git-check")
def v1_inventory_git(req: GitCheckRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "traceability.material.read")
    return compute_git_unreceived(**req.model_dump())


@v1_router.post("/inventory/pnl-split")
def v1_inventory_pnl_split(req: PnlSplitRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "financial.normalization.calculate")
    try:
        return split_pnl_vs_closing_stock(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/country/bridge")
def v1_country_bridge(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    allocation_mode: str = Query(default="OFFICIAL"),
    country: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.decimal_utils import D, d_str
    from app.core.read_cache import cached_read
    from app.domains.context.semantic_model import convert_currency

    require_permission(actor, "financial.country_performance.read")
    enforce_country_scope(actor, country)

    def _compute():
        try:
            res = compute_country_profitability_bridge(period=period, run_id=run_id, allocation_mode=allocation_mode, persist=False)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        scoped = filter_scoped_rows(actor, res.get("country_rows", []))
        if country and country.upper() != "ALL":
            scoped = [r for r in scoped if str(r.get("country", "")).upper() == country.upper()]
        tc = str(currency or "USD").upper()
        if tc != "USD":
            fx = D(convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period).get("rate", "1"))
            res["currency"] = tc
            res["fx_rate"] = d_str(fx, 6)
            converted_rows = []
            for r in scoped:
                rc = dict(r)
                for mf in ("reported_profit", "tp_adjustment", "external_duties_non_eliminable", "extra_tp_duty", "normalized_profit"):
                    if mf in rc and rc[mf] is not None:
                        rc[mf] = d_str(D(str(rc[mf])) * fx, 2)
                rc["currency"] = tc
                converted_rows.append(rc)
            scoped = converted_rows
            gt = dict(res.get("group_totals") or {})
            for gk in ("total_reported_profit", "net_tp_adjustment", "total_external_duties_non_eliminable", "total_normalized_profit"):
                if gk in gt and gt[gk] is not None:
                    gt[gk] = d_str(D(str(gt[gk])) * fx, 2)
            res["group_totals"] = gt
            gc = dict(res.get("group_consolidation") or {})
            if gc.get("bridge_gp") is not None:
                gc["bridge_gp"] = d_str(D(str(gc["bridge_gp"])) * fx, 2)
            res["group_consolidation"] = gc
            res["tp_events"] = [
                {
                    **ev,
                    "net_value": d_str(D(str(ev["net_value"])) * fx, 2) if ev.get("net_value") is not None else None,
                    "tp_shift_amount": d_str(D(str(ev["tp_shift_amount"])) * fx, 2) if ev.get("tp_shift_amount") is not None else None,
                }
                for ev in (res.get("tp_events") or [])
            ]
            res["bearing_attributions"] = [
                {
                    **ba,
                    **{k: d_str(D(str(ba[k])) * fx, 2) for k in ("net_sales", "target_fixed_profit", "standard_tp_adjustment", "retained_impact", "passed_through_impact") if ba.get(k) is not None},
                }
                for ba in (res.get("bearing_attributions") or [])
            ]
        res["country_rows"] = scoped
        res["scoped_access"] = not actor.is_global_countries()
        return res

    cache_key = (
        period, run_id, allocation_mode, country, currency,
        actor.role_id, tuple(sorted(actor.allowed_countries)), tuple(sorted(actor.allowed_entities)),
    )
    return cached_read("country_bridge", cache_key, _compute)


@v1_router.get("/country/products")
def v1_country_products(
    period: str = Query(default="2025-12"),
    fg_ipc: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.decimal_utils import D, d_str
    from app.core.read_cache import cached_read
    from app.domains.context.semantic_model import convert_currency
    from app.domains.finance.country_engine import get_product_profitability_journey

    require_permission(actor, "financial.country_performance.read")
    allowed_c = None if actor.is_global_countries() else set(actor.allowed_countries)
    tc = str(currency or "USD").upper()
    cache_key = (period, fg_ipc, tc, tuple(sorted(allowed_c)) if allowed_c is not None else None)

    def _compute():
        res = get_product_profitability_journey(period=period, fg_ipc=fg_ipc, allowed_countries=allowed_c)
        if tc != "USD":
            fx = D(convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period).get("rate", "1"))
            res["currency"] = tc
            for p in res.get("products", []):
                for k in ("external_revenue", "standard_cogs"):
                    if p.get(k) is not None:
                        p[k] = d_str(D(str(p[k])) * fx, 2)
            if res.get("selected_product"):
                for k in ("external_revenue", "standard_cogs"):
                    if res["selected_product"].get(k) is not None:
                        res["selected_product"][k] = d_str(D(str(res["selected_product"][k])) * fx, 2)
            for cp in res.get("country_profitability", []):
                for k in ("external_revenue", "intercompany_revenue", "manufacturing_cost", "logistics_duties", "reported_profit", "tp_adjustment", "normalized_profit"):
                    if cp.get(k) is not None:
                        cp[k] = d_str(D(str(cp[k])) * fx, 2)
            gs = res.get("group_product_summary") or {}
            for k in ("external_revenue", "group_reported_profit", "group_normalized_profit", "group_net_tp_adjustment"):
                if gs.get(k) is not None:
                    gs[k] = d_str(D(str(gs[k])) * fx, 2)
        else:
            res["currency"] = "USD"
        return res

    return cached_read("country_products", cache_key, _compute)


class CountryValidateRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    comment: str = ""


@v1_router.post("/country/validate")
def v1_country_validate(req: CountryValidateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.finance.country_engine import validate_country_profitability

    require_any_permission(actor, "financial.country_performance.read", "financial.normalization.calculate")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    try:
        return validate_country_profitability(
            period=req.period, country=req.country, actor_id=actor.user_id, comment=req.comment,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/country/bilateral-check")
def v1_bilateral_check(req: BilateralCheckRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.country_performance.read", "tax.policy.read")
    if restricted(actor) and not (actor.is_entity_allowed(req.supplying_entity) or actor.is_entity_allowed(req.receiving_entity)):
        raise HTTPException(
            status_code=403,
            detail=f"Data scope violation: user '{actor.user_id}' lacks access to bilateral pair '{req.supplying_entity}' -> '{req.receiving_entity}'.",
        )
    return compute_bilateral_tp_profit_shift(**req.model_dump())


@v1_router.get("/reconciliation/parallel")
def v1_parallel_reconciliation(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.parallel_reconciler import reconcile_parallel_benchmark

    require_any_permission(actor, "financial.reconciliation.read", "financial.normalization.read", "audit.financial_evidence.read", "executive.overview.read")
    enforce_country_scope(actor, country)
    return reconcile_parallel_benchmark(period=period, scope=financial_scope(actor, country))


@v1_router.get("/reconciliation/workspace")
def v1_reconciliation_workspace(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.finance.reconciliation_service import get_financial_reconciliation_workspace

    require_any_permission(actor, "financial.reconciliation.read", "financial.normalization.read", "audit.financial_evidence.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    cache_key = (
        period, country, currency,
        actor.role_id, tuple(sorted(sc.entities)) if sc else None, tuple(sorted(sc.plants)) if sc else None,
    )
    return cached_read(
        "reconciliation_workspace",
        cache_key,
        lambda: get_financial_reconciliation_workspace(actor=actor, period=period, country=country, currency=currency, scope=sc),
    )


class ReconImportRequest(BaseModel):
    csv_text: str
    workbook_version: str = "UPLOADED_CSV"


@v1_router.post("/reconciliation/import-reference")
def v1_reconciliation_import(req: ReconImportRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.finance.reconciliation_service import import_finance_parallel_csv

    require_any_permission(actor, "financial.reconciliation.read", "financial.normalization.calculate")
    try:
        return import_finance_parallel_csv(csv_text=req.csv_text, workbook_version=req.workbook_version)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ReconValidateRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    comment: str = ""


@v1_router.post("/reconciliation/validate")
def v1_reconciliation_validate(req: ReconValidateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.finance.reconciliation_service import validate_reconciliation_package

    require_any_permission(actor, "financial.reconciliation.read", "financial.normalization.calculate")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    try:
        return validate_reconciliation_package(actor=actor, period=req.period, country=req.country, comment=req.comment)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/close/runs")
def v1_execute_close(req: ExecuteCloseRunRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.calculate")
    return execute_close_run(
        period=req.period,
        run_mode=req.run_mode,
        decomposition_mode=req.decomposition_mode,
        variance_basis=req.variance_basis,
        inventory_method=req.inventory_method,
        tp_event_id=req.tp_event_id,
        submitted_by=actor.user_id,
        actor_role=actor.role,
        correlation_id=actor.correlation_id,
        sync=req.sync,
    )


@v1_router.get("/finance/receipts")
def higher_markup_receipts(period: str, country: str, actor: ActorContext = Depends(get_actor_context)):
    require_permission(actor, "traceability.material.read")
    require_permission(actor, "financial.normalization.read")
    if actor.role_id not in ("ROLE-PREP", "ROLE-REVIEW") or any("*" not in scope for scope in
            (actor.allowed_countries, actor.allowed_entities, actor.allowed_plants)):
        raise HTTPException(403, "Requires a global finance demonstration account")
    if (actor.period_from and period < actor.period_from) or (actor.period_to and period > actor.period_to):
        raise HTTPException(403, "Period outside account scope")
    conn = get_db_connection()
    try:
        rows = conn.execute("""
            SELECT m.ipc, m.batch_id, m.plant_id, m.signed_qty, m.uom, m.posting_date,
                   v.seller_entity, v.buyer_entity, v.previous_markup, v.current_markup,
                   v.markup_version_id, v.valid_from, v.pricing_group, v.sales_org, v.valid_to,
                   (SELECT material_description FROM D15_material_plant_master p
                    WHERE p.ipc=m.ipc AND p.plant_id=m.plant_id ORDER BY valid_from DESC LIMIT 1) AS material
            FROM D22_inventory_movement m JOIN D12_tp_markup_version v
              ON m.markup_version_id=v.markup_version_id AND m.ipc=v.ipc
            WHERE m.period=? AND m.movement_type='RECEIPT' AND m.signed_qty>0
              AND v.current_markup>v.previous_markup AND v.approval_status='APPROVED'
              AND (?='ALL' OR v.buyer_entity='DEMO-E-' || ?)
            ORDER BY v.current_markup-v.previous_markup DESC, m.posting_date, m.batch_id
        """, (period,country,country))
        return [dict(row) for row in rows]
    finally:
        conn.close()


@v1_router.get("/close/runs")
def v1_list_runs(period: Optional[str] = Query(default=None), actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "executive.overview.read", "audit.history.read", "financial.reconciliation.read")
    return list_close_runs(period=period)


@v1_router.get("/close/runs/{run_id}")
def v1_get_run(run_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "executive.overview.read", "audit.history.read")
    return get_close_run(run_id=run_id)


@v1_router.post("/close/runs/{run_id}/approve")
def v1_approve_run(run_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.approve")
    return approve_close_run(
        run_id=run_id,
        approver_id=actor.user_id,
        approver_role=actor.role,
        correlation_id=actor.correlation_id,
    )


@v1_router.get("/close/jobs/{job_id}")
def v1_job_status(job_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "financial.normalization.read", "data.pipeline.execute")
    return get_job_status(job_id=job_id)


@v1_router.post("/close/jobs/{job_id}/cancel")
def v1_job_cancel(job_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "financial.normalization.calculate")
    return cancel_job(job_id=job_id)


@v1_router.get("/exceptions/workspace")
def v1_exceptions_workspace(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.workflows.exceptions_workspace_service import get_exceptions_workspace

    require_any_permission(
        actor,
        "financial.exception.assign",
        "financial.exception.resolve",
        "audit.financial_evidence.read",
        "executive.overview.read",
    )
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return cached_read(
        "exceptions_ws",
        (actor.user_id, period, country, currency),
        lambda: get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency),
    )


@v1_router.post("/exceptions/workspace/evaluate-triggers")
def v1_exceptions_evaluate_triggers(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.exceptions_workspace_service import evaluate_exceptions_triggers

    require_any_permission(actor, "financial.exception.assign", "financial.normalization.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return evaluate_exceptions_triggers(actor=actor, period=period, country=country, currency=currency)


@v1_router.post("/exceptions/workspace/{exception_id}/escalate")
def v1_exceptions_escalate(
    exception_id: str,
    req: EscalateExceptionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.exceptions_workspace_service import escalate_exception_issue

    require_permission(actor, "financial.exception.assign")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return escalate_exception_issue(
        actor=actor,
        exception_id=exception_id,
        responsible_team=req.responsible_team,
        request_type=req.request_type,
        message=req.message,
        period=req.period,
        country=req.country,
        currency=req.currency,
    )


@v1_router.post("/exceptions/workspace/{exception_id}/respond")
def v1_exceptions_respond(
    exception_id: str,
    req: ExceptionResponseRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.exceptions_workspace_service import log_exception_response_or_followup

    require_any_permission(actor, "financial.exception.assign", "financial.exception.resolve")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return log_exception_response_or_followup(
        actor=actor,
        exception_id=exception_id,
        action_kind=req.action_kind,
        note=req.note,
        new_owner_team=req.new_owner_team,
        period=req.period,
        country=req.country,
        currency=req.currency,
    )


@v1_router.post("/exceptions/workspace/{exception_id}/verify")
def v1_exceptions_verify(
    exception_id: str,
    req: VerifyResolveExceptionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.exceptions_workspace_service import verify_and_resolve_exception

    require_any_permission(actor, "financial.exception.resolve", "financial.normalization.calculate")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return verify_and_resolve_exception(
        actor=actor,
        exception_id=exception_id,
        mode=req.mode,
        corrective_action=req.corrective_action,
        confirmed_root_cause=req.confirmed_root_cause,
        disposition_reason=req.disposition_reason,
        period=req.period,
        country=req.country,
        currency=req.currency,
    )


@v1_router.post("/exceptions/workspace/{exception_id}/reopen")
def v1_exceptions_reopen(
    exception_id: str,
    req: ReopenExceptionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.exceptions_workspace_service import reopen_resolved_exception

    require_any_permission(actor, "financial.exception.assign", "financial.exception.resolve")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return reopen_resolved_exception(
        actor=actor,
        exception_id=exception_id,
        reason=req.reason,
        period=req.period,
        country=req.country,
        currency=req.currency,
    )


@v1_router.get("/exceptions")
def v1_list_exceptions(period: Optional[str] = Query(default=None), actor: ActorContext = Depends(get_actor_context)) -> List[Dict[str, Any]]:
    require_any_permission(actor, "financial.exception.assign", "financial.exception.resolve", "audit.financial_evidence.read", "executive.overview.read")
    return list_exceptions(period=period, actor=actor)


@v1_router.post("/exceptions")
def v1_create_exception(req: CreateExceptionRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.core.read_cache import invalidate_read_cache

    require_permission(actor, "financial.exception.assign")
    out = create_exception(
        **req.model_dump(),
        actor_id=actor.user_id,
        actor_role=actor.role,
        correlation_id=actor.correlation_id,
    )
    invalidate_read_cache()
    return out


@v1_router.post("/exceptions/{exception_id}/resolve")
def v1_resolve_exception(
    exception_id: str, req: ResolveExceptionRequest, actor: ActorContext = Depends(get_actor_context)
) -> Dict[str, Any]:
    from app.core.read_cache import invalidate_read_cache

    require_permission(actor, "financial.exception.resolve")
    if restricted(actor) and not any(e["exception_id"] == exception_id for e in list_exceptions(actor=actor)):
        raise HTTPException(status_code=403, detail="Exception outside authorized scope")
    out = resolve_exception(
        exception_id=exception_id,
        resolution_note=req.resolution_note,
        actor_id=actor.user_id,
        actor_role=actor.role,
        correlation_id=actor.correlation_id,
    )
    invalidate_read_cache()
    return out


@v1_router.get("/explain/{metric_id}")
def v1_explain_metric(
    metric_id: str,
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
    variance_basis: str = "actual_qty",
    decomposition_mode: str = "cost_first",
    phase_override: Optional[str] = None,
    inventory_method: str = "FIFO",
) -> Dict[str, Any]:
    require_any_permission(
        actor,
        "financial.normalization.read",
        "financial.country_performance.read",
        "audit.financial_evidence.read",
        "manufacturing.variance.read",
        "executive.overview.read",
    )
    enforce_country_scope(actor, country)
    return get_metric_explainability(
        scope=financial_scope(actor, country),
        variance_basis=variance_basis, decomposition_mode=decomposition_mode,
        phase_override=phase_override, inventory_method=inventory_method,
        metric_id=metric_id,
        period=period,
        run_id=run_id,
        allowed_entities=list(actor.allowed_entities),
        allowed_plants=list(actor.allowed_plants),
    )


@v1_router.post("/assistant/query")
def v1_assistant_query(req: AssistantQueryRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "ai.assistant.use")
    return answer_grounded_query(
        scope=financial_scope(actor),
        question=req.question,
        period=req.period,
        run_id=req.run_id,
        actor_role=actor.role,
        allowed_countries=list(actor.allowed_countries),
        allowed_entities=list(actor.allowed_entities),
        actor_permissions=actor.permissions,
    )


@v1_router.get("/reports/export")
def v1_export_report(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    fmt: str = Query(default="csv"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
):
    require_any_permission(actor, "financial.adjustment.export", "audit.report.export")
    if run_id:
        from contextlib import closing
        from app.api.desk import guard
        with closing(get_db_connection()) as db:
            row=db.execute("SELECT * FROM finance_runs WHERE run_id=?",(run_id,)).fetchone()
            if row and row['submitted_by']=='analyst.finance':
                if row['period']!=period:
                    raise HTTPException(409,"Report period does not match the calculation.")
                if row['is_immutable']:
                    guard(db,row)
    out = generate_export_bytes(
        scope=financial_scope(actor),
        period=period,
        run_id=run_id,
        fmt=fmt,
        currency=currency,
        allowed_countries=list(actor.allowed_countries),
        allowed_entities=list(actor.allowed_entities),
    )
    return StreamingResponse(
        io.BytesIO(out["content_bytes"]),
        media_type=out["media_type"],
        headers={"Content-Disposition": f'attachment; filename="{out["filename"]}"'},
    )


@v1_router.get("/reports/catalog")
def v1_reports_catalog(
    period: str = Query(default="2025-12"),
    run_id: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.reporting.report_suite import build_seven_reports_payload

    require_any_permission(actor, "financial.adjustment.export", "audit.report.export", "financial.normalization.read", "executive.overview.read")
    return build_seven_reports_payload(period=period, run_id=run_id, scope=financial_scope(actor), currency=currency)


@v1_router.get("/reports-workspace/overview")
def v1_reports_workspace_overview(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    submission_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.reporting.reports_workspace_service import get_reports_workspace_overview

    require_any_permission(actor, "financial.adjustment.export", "audit.report.export", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return cached_read(
        "reports_ws",
        (actor.user_id, period, country, currency, submission_id or ""),
        lambda: get_reports_workspace_overview(actor=actor, period=period, country=country, currency=currency, submission_id=submission_id),
    )


@v1_router.get("/reports-workspace/submissions/{submission_id}")
def v1_reports_submission_detail(
    submission_id: str,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.reporting.reports_workspace_service import get_submission_snapshot_detail

    require_any_permission(actor, "financial.adjustment.export", "audit.report.export", "financial.normalization.read", "executive.overview.read")
    return get_submission_snapshot_detail(actor=actor, submission_id=submission_id)


@v1_router.post("/reports-workspace/submit")
def v1_reports_workspace_submit(
    req: ReportsSubmitRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.reporting.reports_workspace_service import submit_reporting_package

    require_any_permission(actor, "financial.normalization.submit", "financial.normalization.calculate")
    return submit_reporting_package(
        actor=actor,
        period=req.period,
        country=req.country,
        currency=req.currency,
        submission_note=req.submission_note,
        parent_submission_id=req.parent_submission_id,
    )


@v1_router.post("/reports-workspace/submissions/{submission_id}/review")
def v1_reports_workspace_review(
    submission_id: str,
    req: ReportsReviewRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.reporting.reports_workspace_service import review_reporting_submission

    require_permission(actor, "financial.normalization.approve")
    return review_reporting_submission(
        actor=actor,
        submission_id=submission_id,
        decision=req.decision,
        feedback=req.feedback,
        component_decisions=[cd.model_dump() for cd in req.component_decisions] if req.component_decisions else None,
    )


@v1_router.get("/reports-workspace/export")
def v1_reports_workspace_export(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    fmt: str = Query(default="pdf"),
    submission_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
):
    from app.domains.reporting.reports_workspace_service import export_scoped_report_file

    require_any_permission(actor, "financial.adjustment.export", "audit.report.export")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    out = export_scoped_report_file(
        actor=actor,
        period=period,
        country=country,
        currency=currency,
        fmt=fmt,
        submission_id=submission_id,
    )
    return StreamingResponse(
        io.BytesIO(out["content_bytes"]),
        media_type=out["media_type"],
        headers={"Content-Disposition": f'attachment; filename="{out["filename"]}"'},
    )


@v1_router.get("/audit/events")
def v1_audit_events(limit: int = Query(default=100, le=500), actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "audit.history.read", "admin.security.read", "tax.policy.read", "financial.exception.resolve")
    # Global auditors and security admins see full event stream; functional specialists see scoped/domain governance logs
    is_full_auditor = actor.has_permission("audit.history.read") or actor.has_permission("admin.security.read")
    trail = get_audit_trail(limit=limit, actor_id=actor.user_id if (restricted(actor) and not is_full_auditor) else None)
    if not is_full_auditor:
        # Exclude internal IAM/permission admin records from tax/supply-chain audit log views
        evs = trail.get("application_audit_events", [])
        trail["application_audit_events"] = [
            e for e in evs if not str(e.get("action", "")).startswith(("ADMIN_", "IAM_"))
        ]
    return trail


@v1_router.get("/semantic/glossary")
def v1_semantic_glossary(actor: ActorContext = Depends(get_actor_context)) -> List[Dict[str, Any]]:
    require_any_permission(
        actor,
        "data.integration.configure",
        "data.dataset.read",
        "audit.financial_evidence.read",
        "tax.policy.read",
        "financial.normalization.read",
        "executive.overview.read",
    )
    return get_semantic_glossary()


@v1_router.get("/config/policies")
def v1_get_policies(actor: ActorContext = Depends(get_actor_context)) -> List[Dict[str, Any]]:
    require_any_permission(actor, "admin.settings.manage", "tax.policy.read", "financial.normalization.read", "audit.financial_evidence.read")
    return get_policies()


@v1_router.post("/config/policies")
def v1_update_policy(req: PolicyUpdateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.settings.manage")
    return update_policy(**req.model_dump(), actor_id=actor.user_id)


@v1_router.get("/planning/state3/overview")
def v1_state3_overview(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "optimization.scenario.compare", "optimization.recommendation.review", "tax.scenario.evaluate")
    return get_state3_planning_overview()


@v1_router.post("/planning/state3/compare-routes")
def v1_state3_compare_routes(req: CompareRoutesRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_any_permission(actor, "optimization.scenario.create", "optimization.scenario.compare", "tax.scenario.evaluate")
    return compare_state3_routes(routes=req.routes, actor_id=actor.user_id)


@v1_router.get("/intelligence/workspace")
def v1_intelligence_workspace(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    run_id: Optional[str] = Query(default=None),
    variance_basis: str = Query(default="actual_qty"),
    decomposition_mode: str = Query(default="cost_first"),
    inventory_method: str = Query(default="FIFO"),
    actor: ActorContext = Depends(get_actor_context),
    phase_override: Optional[str] = None,
) -> Dict[str, Any]:
    from app.domains.intelligence.service import build_role_workspace_intelligence

    enforce_country_scope(actor, country)
    return build_role_workspace_intelligence(
        actor=actor,
        period=period,
        country=country,
        currency=currency,
        run_id=run_id,
        variance_basis=variance_basis,
        decomposition_mode=decomposition_mode,
        inventory_method=inventory_method,
        phase_override=phase_override,
    )


class ContextualAskRequest(BaseModel):
    question: str
    period: str = "2025-12"
    active_page: str = "overview"
    active_country: Optional[str] = None
    active_material: Optional[str] = None
    run_id: Optional[str] = None
    history: Optional[List[Dict[str, str]]] = None


@v1_router.post("/intelligence/ask")
def v1_intelligence_ask(req: ContextualAskRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.intelligence.service import run_contextual_ai_assistant

    require_permission(actor, "ai.assistant.use")
    enforce_country_scope(actor, req.active_country)
    return run_contextual_ai_assistant(
        actor=actor,
        question=req.question,
        period=req.period,
        active_page=req.active_page,
        active_country=req.active_country,
        active_material=req.active_material,
        run_id=req.run_id,
        history=req.history,
    )


class PlantEvidenceRequest(BaseModel):
    period: str = "2025-12"
    plant_id: str
    order_id: str
    explanation: str


@v1_router.post("/manufacturing/evidence")
def v1_submit_plant_evidence(req: PlantEvidenceRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "manufacturing.evidence.submit")
    enforce_plant_scope(actor, req.plant_id)
    return create_exception(
        period=req.period,
        category="PLANT_VARIANCE_EVIDENCE",
        severity="MEDIUM",
        title=f"Plant {req.plant_id} explanation for order {req.order_id}",
        detail=req.explanation,
        owner_role="Finance Controller",
        actor_id=actor.user_id,
        actor_role=actor.role,
        correlation_id=actor.correlation_id,
    )


@v1_router.get("/graph/diagnostics")
def v1_graph_diagnostics(period: str = Query(default="2025-12"), actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.lineage.service import build_state2_multidigraph

    require_any_permission(actor, "data.graph.diagnostics", "traceability.graph.explore")
    G, meta = build_state2_multidigraph(period=period)
    edge_types: Dict[str, int] = {}
    for _, _, _, ed in G.edges(keys=True, data=True):
        rel = str(ed.get("relationship", "UNKNOWN"))
        edge_types[rel] = edge_types.get(rel, 0) + 1
    return {
        "period": period,
        "node_count": G.number_of_nodes(),
        "edge_count": G.number_of_edges(),
        "is_multidigraph": G.is_multigraph(),
        "relationship_counts": edge_types,
        "metadata": meta,
    }


# ---------------------------------------------------------------------------
# Proactive Triggers, Cross-Role Collaboration Workflows & Role Overviews
# ---------------------------------------------------------------------------


class WorkflowActionRequest(BaseModel):
    action: str
    comment: str = ""


class WorkflowHandoffRequest(BaseModel):
    workflow_type: str = "WORKFLOW_A"
    title: str
    target_role: str
    period: str = "2025-12"
    country: str = "ALL"
    material_id: Optional[str] = None
    summary: str = ""
    quantified_impact_usd: str = "0.00"


@v1_router.get("/workflows/triggers")
def v1_workflow_triggers(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import detect_proactive_triggers

    enforce_country_scope(actor, country)
    return detect_proactive_triggers(actor=actor, period=period, country=country)


@v1_router.get("/workflows/items")
def v1_workflow_items(
    period: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import list_cross_role_workflows

    return list_cross_role_workflows(actor=actor, period=period)


@v1_router.post("/workflows/items/{workflow_id}/act")
def v1_workflow_act(
    workflow_id: str,
    req: WorkflowActionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import act_on_workflow

    return act_on_workflow(actor=actor, workflow_id=workflow_id, action=req.action, comment=req.comment)


@v1_router.post("/workflows/handoff")
def v1_workflow_handoff(
    req: WorkflowHandoffRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import create_handoff

    require_any_permission(actor, "workflow.handoff.submit", "tax.policy.propose", "financial.normalization.submit", "financial.exception.assign")
    return create_handoff(
        actor=actor,
        workflow_type=req.workflow_type,
        title=req.title,
        target_role=req.target_role,
        period=req.period,
        country=req.country,
        material_id=req.material_id,
        summary=req.summary,
        quantified_impact_usd=req.quantified_impact_usd,
    )


@v1_router.get("/tax/overview")
def v1_tax_overview(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import build_tax_overview

    if actor.persona_key != "auditor":
        require_any_permission(actor, "tax.policy.propose", "tax.scenario.evaluate", "methodology.policy.govern")
    enforce_country_scope(actor, country)
    return build_tax_overview(actor=actor, period=period, country=country)


@v1_router.get("/supply-chain/overview")
def v1_supply_chain_overview(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import build_supply_chain_overview

    if actor.persona_key not in ("cfo", "regional_director", "auditor"):
        require_permission(actor, "optimization.scenario.create")
    enforce_country_scope(actor, country)
    return build_supply_chain_overview(actor=actor, period=period, country=country)


@v1_router.get("/cfo/overview")
def v1_cfo_overview(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.service import build_cfo_overview

    if actor.persona_key != "auditor":
        require_any_permission(actor, "decision.executive.act", "financial.normalization.approve")
    enforce_country_scope(actor, country)
    return build_cfo_overview(actor=actor, period=period, country=country, currency=currency)


# --- Stage 3: Shared Context Foundation Routes ---

class SemanticQueryRequest(BaseModel):
    metric_id: str
    period: str = "2025-12"
    entity_id: Optional[str] = None
    plant_id: Optional[str] = None
    target_currency: str = "USD"


class RagSearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=6, ge=1, le=25)
    include_drafts: bool = False


class Ck13nRequest(BaseModel):
    parent_ipc: str
    plant_id: Optional[str] = None
    period: str = "2025-12"


class FxConvertRequest(BaseModel):
    amount: Any
    from_currency: str
    to_currency: str
    period: str = "2025-12"


class UomConvertRequest(BaseModel):
    qty: Any
    material_id: str
    from_uom: str
    to_uom: str


@v1_router.get("/context/semantic-model")
def v1_context_semantic_model(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.semantic_model import get_semantic_model_catalog

    require_any_permission(actor, "data.dataset.read", "financial.normalization.read", "tax.policy.read", "traceability.material.read", "executive.overview.read")
    return get_semantic_model_catalog()


@v1_router.post("/context/query")
def v1_context_governed_query(req: SemanticQueryRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.semantic_model import GOVERNED_METRICS, execute_governed_semantic_query

    spec = GOVERNED_METRICS.get(req.metric_id)
    if spec:
        require_any_permission(actor, spec["permission"], "executive.overview.read")
    enforce_entity_scope(actor, req.entity_id)
    enforce_plant_scope(actor, req.plant_id)
    try:
        return execute_governed_semantic_query(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/context/rules")
def v1_context_rules(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.rules_engine import get_rules_catalog

    require_any_permission(actor, "tax.policy.read", "financial.normalization.read", "audit.financial_evidence.read", "executive.overview.read")
    return get_rules_catalog()


@v1_router.post("/context/rules/non-summation-check")
def v1_context_non_summation_check(metrics: List[str], actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.rules_engine import enforce_non_summation_guard

    require_any_permission(actor, "financial.normalization.read", "tax.policy.read", "executive.overview.read")
    return enforce_non_summation_guard(metrics)


@v1_router.get("/context/knowledge-graph")
def v1_context_knowledge_graph(
    period: str = Query(default="2025-12"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.context.knowledge_graph import build_unified_knowledge_graph

    require_any_permission(actor, "traceability.material.read", "financial.normalization.read", "executive.overview.read")
    if restricted(actor):
        require_any_permission(actor, "traceability.material.read", "financial.normalization.read")
    res = build_unified_knowledge_graph(period=period)
    if restricted(actor):
        res["scope_note"] = f"Restricted actor scope: entities={list(actor.allowed_entities)}, plants={list(actor.allowed_plants)}"
    return res


@v1_router.get("/context/lineage/{target_id}")
def v1_context_trace_lineage(
    target_id: str,
    period: str = Query(default="2025-12"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.context.knowledge_graph import trace_financial_lineage

    require_any_permission(actor, "traceability.material.read", "audit.financial_evidence.read", "financial.normalization.read")
    res = trace_financial_lineage(target_id=target_id, period=period)
    if restricted(actor):
        allowed_p = {p.upper() for p in actor.allowed_plants}
        allowed_e = {e.upper() for e in actor.allowed_entities}
        scoped_d14 = [
            r for r in res.get("d14_flow_paths", [])
            if str(r.get("origin_plant", "")).upper() in allowed_p
            or str(r.get("production_plant", "")).upper() in allowed_p
            or str(r.get("destination_entity", "")).upper() in allowed_e
        ]
        if res.get("d14_flow_paths") and not scoped_d14:
            raise HTTPException(status_code=403, detail=f"Data scope violation: lineage target '{target_id}' is outside authorized plants/entities.")
        res["d14_flow_paths"] = scoped_d14
        res["total_provenance_links"] = len(scoped_d14) + len(res.get("e05_lineage_records", [])) + len(res.get("recognition_links", []))
    return res


@v1_router.post("/context/ck13n-drilldown")
def v1_context_ck13n(req: Ck13nRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.knowledge_graph import ck13n_cost_component_drilldown

    require_any_permission(actor, "financial.variance.read", "financial.normalization.read", "traceability.material.read")
    enforce_plant_scope(actor, req.plant_id)
    res = ck13n_cost_component_drilldown(**req.model_dump())
    if restricted(actor):
        res["level_1_components"] = filter_scoped_rows(actor, res.get("level_1_components", []))
        res["related_period_variances"] = filter_scoped_rows(actor, res.get("related_period_variances", []))
    return res


@v1_router.post("/context/rag-search")
def v1_context_rag_search(req: RagSearchRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.hybrid_rag import hybrid_retrieve_context

    require_any_permission(actor, "tax.policy.read", "financial.normalization.read", "traceability.material.read", "executive.overview.read", "ai.assistant.ask")
    return hybrid_retrieve_context(
        query=req.query,
        top_k=req.top_k,
        persona_key=actor.persona_key,
        include_drafts=req.include_drafts and actor.has_permission("tax.policy.approve"),
    )


@v1_router.get("/context/sap-adapters")
def v1_context_sap_adapters(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.ingestion_adapters import get_sap_adapter_contracts

    require_any_permission(actor, "data.integration.configure", "data.dataset.read", "financial.normalization.read")
    return get_sap_adapter_contracts()


class IngestUploadRequest(BaseModel):
    filename: str
    adapter_id: str = "SAP_ZPR_VARIANCE"
    content_base64: Optional[str] = None
    csv_text: Optional[str] = None


@v1_router.post("/context/ingest-upload")
def v1_context_ingest_upload(
    req: IngestUploadRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    import base64
    from app.domains.context.ingestion_adapters import parse_and_validate_upload

    require_any_permission(actor, "data.ingestion.execute", "data.integration.configure")
    if req.content_base64:
        content = base64.b64decode(req.content_base64)
    elif req.csv_text is not None:
        content = req.csv_text.encode("utf-8")
    else:
        raise HTTPException(status_code=422, detail="Provide either content_base64 or csv_text.")
    try:
        return parse_and_validate_upload(
            filename=req.filename,
            file_bytes=content,
            adapter_id=req.adapter_id,
            actor_id=actor.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/context/fx-convert")
def v1_context_fx_convert(req: FxConvertRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.semantic_model import convert_currency

    require_any_permission(actor, "financial.normalization.read", "tax.policy.read", "executive.overview.read")
    try:
        return convert_currency(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/context/uom-convert")
def v1_context_uom_convert(req: UomConvertRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.semantic_model import convert_uom

    require_any_permission(actor, "traceability.material.read", "financial.normalization.read")
    try:
        return convert_uom(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --- Stage 4: UC1-UC6 Entity Resolution, Dynamic IC Changes, Statistical Variance Outliers & 16-Trigger Engine ---

class IdentityResolveRequest(BaseModel):
    source_keys: List[str]


@v1_router.post("/master/resolve-identity")
def v1_master_resolve_identity(req: IdentityResolveRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.master.service import resolve_erp_identity_candidates

    require_any_permission(actor, "tax.policy.read", "data.dataset.read", "financial.normalization.read")
    return resolve_erp_identity_candidates(source_keys=req.source_keys)


@v1_router.get("/master/ic-changes")
def v1_master_ic_changes(
    period: str = Query(default="2025-12"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.master.service import detect_dynamic_ic_changes

    require_any_permission(actor, "tax.policy.read", "traceability.material.read", "financial.normalization.read")
    res = detect_dynamic_ic_changes(period=period)
    if restricted(actor):
        res["markup_shifts_detected"] = [
            r for r in res.get("markup_shifts_detected", [])
            if actor.is_entity_allowed(str(r.get("seller_entity") or "")) or actor.is_entity_allowed(str(r.get("buyer_entity") or ""))
        ]
        res["missing_or_unapproved_rules"] = [
            r for r in res.get("missing_or_unapproved_rules", [])
            if actor.is_entity_allowed(str(r.get("seller_entity") or "")) or actor.is_entity_allowed(str(r.get("buyer_entity") or ""))
        ]
        res["scope_filtered"] = True
    return res


@v1_router.get("/variance/anomalies")
def v1_variance_anomalies(
    period: str = Query(default="2025-12"),
    z_threshold: float = Query(default=2.0, ge=0.5, le=10.0),
    top_k: int = Query(default=15, ge=1, le=100),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.variance_engine import detect_variance_anomalies

    require_any_permission(actor, "financial.variance.read", "financial.normalization.read", "executive.overview.read")
    return detect_variance_anomalies(period=period, z_threshold=z_threshold, top_k=top_k)


@v1_router.get("/workflows/triggers/comprehensive")
def v1_comprehensive_triggers(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.trigger_engine import evaluate_all_business_triggers

    enforce_country_scope(actor, country)
    return evaluate_all_business_triggers(actor=actor, period=period, country=country)


# --- Stage 5: Genuine UC7 Forecasting + Backtest & UC8 Constrained Route Optimizer ---

class ForecastRunRequest(BaseModel):
    period: str = "2025-12"
    fg_ipc: Optional[str] = None
    destination_country: Optional[str] = None
    tp_shock_pct: float = 0.0
    demand_multiplier: float = 1.0
    horizon_months: int = Field(default=3, ge=1, le=12)


class OptimizerSolveRequest(BaseModel):
    period: str = "2025-12"
    demand_scale: float = Field(default=1.0, gt=0.0, le=20.0)
    thailand_tax_override_pct: Optional[float] = None
    philippines_tax_override_pct: Optional[float] = None
    enforce_qualification: bool = True


@v1_router.post("/planning/forecast/run")
def v1_forecast_run(req: ForecastRunRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.planning.forecast_engine import generate_tp_impact_forecast

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read", "executive.overview.read")
    return generate_tp_impact_forecast(**req.model_dump())


@v1_router.get("/planning/forecast/backtest")
def v1_forecast_backtest(
    fg_ipc: Optional[str] = Query(default=None),
    destination_country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_engine import run_leak_free_backtest

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    return run_leak_free_backtest(fg_ipc=fg_ipc, destination_country=destination_country)


class ForecastSimulateRequest(BaseModel):
    scenario_type: str = "MARKUP_CHANGE"
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"
    material_id: Optional[str] = None
    product_id: Optional[str] = None
    route_id: Optional[str] = None
    horizon_months: int = Field(default=3, ge=3, le=12)
    proposed_markup_pct: Optional[float] = None
    cost_delta_pct: float = 0.0
    demand_delta_pct: float = 0.0
    consumption_delta_pct: float = 0.0
    production_delta_pct: float = 0.0
    delay_months: int = 0
    fx_shock_pct: float = 0.0


class SavePlanningScenarioRequest(BaseModel):
    name: str
    simulation: Dict[str, Any]
    parent_scenario_id: Optional[str] = None


class ScenarioActionRequest(BaseModel):
    action: str
    note: str = ""


@v1_router.get("/forecast-workspace/exposure")
def v1_forecast_ws_exposure(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    horizon_months: int = Query(default=3),
    impact_type: str = Query(default="ALL"),
    search: str = Query(default=""),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.planning.forecast_workspace_service import get_exposure_forecast_workspace

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return cached_read(
        "forecast_ws_exposure",
        (actor.user_id, period, country, currency, horizon_months, impact_type, search),
        lambda: get_exposure_forecast_workspace(
            actor=actor, period=period, country=country, currency=currency,
            horizon_months=horizon_months, impact_type=impact_type, search=search,
        ),
    )


@v1_router.get("/forecast-workspace/baselines")
def v1_forecast_ws_baselines(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_workspace_service import get_scenario_baselines

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return get_scenario_baselines(actor=actor, period=period, country=country, currency=currency)


@v1_router.post("/forecast-workspace/simulate")
def v1_forecast_ws_simulate(
    req: ForecastSimulateRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_workspace_service import run_isolated_scenario_simulation

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read", "executive.overview.read")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return run_isolated_scenario_simulation(actor=actor, **req.model_dump())


@v1_router.get("/forecast-workspace/scenarios")
def v1_forecast_ws_list_scenarios(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    include_archived: bool = Query(default=False),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_workspace_service import list_saved_scenarios

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return list_saved_scenarios(actor=actor, period=period, country=country, include_archived=include_archived)


@v1_router.post("/forecast-workspace/scenarios")
def v1_forecast_ws_save_scenario(
    req: SavePlanningScenarioRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_workspace_service import save_scenario_snapshot

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read")
    return save_scenario_snapshot(actor=actor, name=req.name, simulation=req.simulation, parent_scenario_id=req.parent_scenario_id)


@v1_router.post("/forecast-workspace/scenarios/{scenario_id}/act")
def v1_forecast_ws_act_scenario(
    scenario_id: str,
    req: ScenarioActionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_workspace_service import act_on_saved_scenario

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read")
    return act_on_saved_scenario(actor=actor, scenario_id=scenario_id, action=req.action, note=req.note)


class OptimizationSolveWsRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"
    product_id: Optional[str] = None
    market: Optional[str] = None
    demand_scale: float = 1.0
    horizon_months: int = Field(default=3, ge=1, le=12)
    thailand_tax_override_pct: Optional[float] = None
    philippines_tax_override_pct: Optional[float] = None
    freight_delta_pct: float = 0.0
    allow_split_sourcing: bool = True


class SaveOptRecommendationRequest(BaseModel):
    title: str
    justification: str = ""
    optimization_result: Dict[str, Any]
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class OptRecommendationActionRequest(BaseModel):
    action: str
    note: str = ""


@v1_router.get("/optimization-workspace/current-flow")
def v1_opt_ws_current_flow(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    product_id: Optional[str] = Query(default=None),
    market: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.planning.optimization_workspace_service import get_current_flow_workspace

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return cached_read(
        "opt_ws_current",
        (actor.user_id, period, country, currency, product_id or "", market or ""),
        lambda: get_current_flow_workspace(
            actor=actor, period=period, country=country, currency=currency, product_id=product_id, market=market
        ),
    )


@v1_router.post("/optimization-workspace/solve")
def v1_opt_ws_solve(
    req: OptimizationSolveWsRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.optimization_workspace_service import run_optimization_analysis

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read", "executive.overview.read")
    if req.country and req.country != "ALL":
        enforce_country_scope(actor, req.country)
    return run_optimization_analysis(actor=actor, **req.model_dump())


@v1_router.get("/optimization-workspace/recommendations")
def v1_opt_ws_list_recommendations(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    include_archived: bool = Query(default=False),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.optimization_workspace_service import list_optimization_recommendations

    require_any_permission(actor, "optimization.scenario.compare", "optimization.recommendation.review", "financial.normalization.read", "executive.overview.read")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return list_optimization_recommendations(actor=actor, period=period, country=country, include_archived=include_archived)


@v1_router.post("/optimization-workspace/recommendations")
def v1_opt_ws_save_recommendation(
    req: SaveOptRecommendationRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.optimization_workspace_service import save_optimization_recommendation

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "financial.normalization.read")
    return save_optimization_recommendation(actor=actor, **req.model_dump())


@v1_router.post("/optimization-workspace/recommendations/{recommendation_id}/act")
def v1_opt_ws_act_recommendation(
    recommendation_id: str,
    req: OptRecommendationActionRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.optimization_workspace_service import act_on_optimization_recommendation

    require_any_permission(
        actor,
        "optimization.scenario.compare",
        "optimization.recommendation.review",
        "financial.normalization.approve",
        "financial.normalization.read",
    )
    return act_on_optimization_recommendation(actor=actor, recommendation_id=recommendation_id, action=req.action, note=req.note)


@v1_router.post("/planning/optimizer/solve")
def v1_optimizer_solve(req: OptimizerSolveRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization

    require_any_permission(actor, "optimization.scenario.compare", "optimization.scenario.create", "tax.scenario.evaluate", "executive.overview.read")
    return solve_after_tax_route_optimization(**req.model_dump())


@v1_router.get("/intelligence/tools")
def v1_intelligence_tools(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.intelligence.orchestrator import TOOL_SPECS, is_tool_authorized

    require_any_permission(actor, "ai.assistant.ask", "executive.overview.read", "financial.normalization.read", "tax.policy.read")
    return {
        "actor_role": actor.role,
        "tools": [
            {
                "tool": k,
                "description": v["description"],
                "authorized_for_actor": is_tool_authorized(actor, k),
            }
            for k, v in TOOL_SPECS.items()
        ],
    }


@v1_router.get("/infra/readiness")
def v1_infra_readiness(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.infra.adapters import get_infrastructure_readiness

    require_any_permission(actor, "admin.settings.manage", "executive.overview.read", "financial.normalization.read")
    return get_infrastructure_readiness()


# --- SME Requirements Alignment Routes (SL-06 NL Query, UC1/2 Classify, UC5/3 R23 Coverage, UC4/5 SOH Exceptions, UC6/4 Anomalies, R35 Streak, UC7/2 Timing Curve) ---


class NlGovernedQueryRequest(BaseModel):
    question: str
    period: str = "2025-12"
    target_currency: str = "USD"
    entity_id: Optional[str] = None
    plant_id: Optional[str] = None
    as_of_date: Optional[str] = None


@v1_router.post("/context/nl-query")
def v1_context_nl_query(req: NlGovernedQueryRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.context.semantic_model import translate_nl_to_governed_query

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read", "tax.policy.read", "traceability.material.read", "ai.assistant.ask")
    enforce_entity_scope(actor, req.entity_id)
    enforce_plant_scope(actor, req.plant_id)
    return translate_nl_to_governed_query(**req.model_dump())


@v1_router.get("/master/classify-tp")
def v1_master_classify_tp(
    period: str = Query(default="2025-12"),
    confidence_threshold: float = Query(default=0.75, ge=0.1, le=0.99),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.master.service import classify_tp_relevant_materials

    require_any_permission(actor, "tax.policy.read", "traceability.material.read", "financial.normalization.read")
    res = classify_tp_relevant_materials(period=period, confidence_threshold=confidence_threshold, route_low_confidence=True)
    if restricted(actor):
        res["classifications"] = filter_scoped_rows(actor, res.get("classifications", []))
        res["low_confidence_items"] = filter_scoped_rows(actor, res.get("low_confidence_items", []))
    return res


@v1_router.get("/lineage/coverage")
def v1_lineage_coverage(
    period: str = Query(default="2025-12"),
    coverage_target_pct: float = Query(default=95.0, ge=50.0, le=100.0),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.lineage.service import compute_trace_coverage_and_value_propagation

    require_any_permission(actor, "traceability.graph.explore", "traceability.material.read", "financial.normalization.read", "executive.overview.read")
    res = compute_trace_coverage_and_value_propagation(period=period, coverage_target_pct=coverage_target_pct)
    if restricted(actor):
        res["destination_entity_allocations"] = [
            r for r in res.get("destination_entity_allocations", [])
            if actor.is_entity_allowed(str(r.get("destination_entity") or ""))
        ]
        res["scope_filtered"] = True
    return res


@v1_router.get("/inventory/exceptions")
def v1_inventory_exceptions(
    period: str = Query(default="2025-12"),
    z_threshold: float = Query(default=2.5, ge=1.0, le=8.0),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.service import detect_inventory_exceptions_and_exclusions

    require_any_permission(actor, "financial.normalization.read", "financial.exception.assign", "executive.overview.read")
    res = detect_inventory_exceptions_and_exclusions(period=period, z_threshold=z_threshold, route_to_e06=True)
    if restricted(actor):
        res["exceptions"] = filter_scoped_rows(actor, res.get("exceptions", []))
    return res


@v1_router.get("/country/anomalies")
def v1_country_anomalies(
    anchor_period: str = Query(default="2025-12"),
    z_threshold: float = Query(default=2.0, ge=0.5, le=8.0),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.country_engine import detect_country_adjustment_anomalies

    require_any_permission(actor, "financial.country_performance.read", "executive.overview.read", "audit.financial_evidence.read")
    res = detect_country_adjustment_anomalies(anchor_period=anchor_period, z_threshold=z_threshold)
    if restricted(actor):
        res["anomalies"] = filter_scoped_rows(actor, res.get("anomalies", []))
        res["entity_diagnostics"] = filter_scoped_rows(actor, res.get("entity_diagnostics", []))
    return res


@v1_router.get("/reconciliation/parallel/streak")
def v1_parallel_streak(
    anchor_period: str = Query(default="2025-12"),
    required_consecutive_n: int = Query(default=3, ge=1, le=12),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.parallel_reconciler import evaluate_consecutive_parallel_closes

    require_any_permission(actor, "financial.reconciliation.read", "financial.normalization.read", "executive.overview.read")
    return evaluate_consecutive_parallel_closes(
        anchor_period=anchor_period,
        required_consecutive_n=required_consecutive_n,
        scope=financial_scope(actor) if restricted(actor) else None,
    )


@v1_router.get("/planning/flow-through-timing")
def v1_planning_flow_through_timing(
    period: str = Query(default="2025-12"),
    ipc: Optional[str] = Query(default=None),
    plant_id: Optional[str] = Query(default=None),
    horizon_months: int = Query(default=6, ge=1, le=12),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.planning.forecast_engine import predict_markup_flow_through_timing

    require_any_permission(actor, "optimization.scenario.compare", "financial.normalization.read", "executive.overview.read")
    enforce_plant_scope(actor, plant_id)
    return predict_markup_flow_through_timing(period=period, ipc=ipc, plant_id=plant_id, horizon_months=horizon_months)


# --- Manufacturing Variance Intelligence Workspace Endpoints ---

class MvInvestigateRequest(BaseModel):
    period: str = "2025-12"
    product_ipc: Optional[str] = None
    material_ipc: Optional[str] = None
    order_id: Optional[str] = None
    country: Optional[str] = None
    trigger_id: Optional[str] = None
    decomposition_mode: Optional[str] = None
    variance_basis: str = "actual_qty"
    currency: str = "USD"


class MvReviewRequest(BaseModel):
    decision_type: str = "CONFIRM_ATTRIBUTION"
    comment: str = ""


class MvTriggerDispatchRequest(BaseModel):
    event_type: str = "MANUAL_SYNC"
    period: str = "2025-12"
    country: Optional[str] = None
    auto_investigate: bool = True


@v1_router.get("/manufacturing-variance/summary")
def v1_mv_summary(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    entity_id: Optional[str] = Query(default=None),
    plant_id: Optional[str] = Query(default=None),
    product_ipc: Optional[str] = Query(default=None),
    material_ipc: Optional[str] = Query(default=None),
    decomposition_mode: Optional[str] = Query(default=None),
    variance_basis: str = Query(default="actual_qty"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
    from app.domains.finance.variance_investigation_service import detect_mv_anomalies_robust, list_mv_investigations

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    enforce_country_scope(actor, country)
    enforce_entity_scope(actor, entity_id)
    enforce_plant_scope(actor, plant_id)
    sc = financial_scope(actor, country, entity_id, plant_id)
    cache_key = (
        period, country, entity_id, plant_id, product_ipc, material_ipc,
        decomposition_mode, variance_basis, currency,
        actor.role_id, tuple(sorted(sc.entities)) if sc else None, tuple(sorted(sc.plants)) if sc else None,
    )

    def _compute():
        res = build_period_variance_attribution(
            period=period,
            variance_basis=variance_basis,
            decomposition_mode=decomposition_mode,
            country=country,
            entity_id=entity_id,
            plant_id=plant_id,
            product_ipc=product_ipc,
            material_ipc=material_ipc,
            display_currency=currency,
            scope=sc,
        )
        anoms = detect_mv_anomalies_robust(period=period, scope=sc, persist=False)
        invs = list_mv_investigations(actor=actor, period=period, limit=15)
        res["anomalies"] = anoms["alerts"]
        res["investigations"] = invs["investigations"]
        res["filter_options"] = {
            "products": [{"ipc": p["product_ipc"], "name": p["product_name"], "country": p["country"]} for p in res["affected_products"]],
            "materials": [{"ipc": m["material_ipc"], "name": m["material_name"]} for m in res["affected_materials"]],
            "countries": sorted({p["country"] for p in res["affected_products"] if p["country"]}),
        }
        return res

    return cached_read("mv_summary", cache_key, _compute)


@v1_router.get("/manufacturing-variance/trend")
def v1_mv_trend(
    period: str = Query(default="2025-12"),
    months: int = Query(default=12, ge=3, le=24),
    country: Optional[str] = Query(default=None),
    product_ipc: Optional[str] = Query(default=None),
    material_ipc: Optional[str] = Query(default=None),
    decomposition_mode: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.variance_attribution_engine import compute_variance_trend

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    enforce_country_scope(actor, country)
    sc = financial_scope(actor, country)
    return compute_variance_trend(
        anchor_period=period,
        months=months,
        decomposition_mode=decomposition_mode,
        country=country,
        product_ipc=product_ipc,
        material_ipc=material_ipc,
        display_currency=currency,
        scope=sc,
    )


@v1_router.get("/manufacturing-variance/anomalies")
def v1_mv_anomalies(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    materiality_usd: float = Query(default=500.0, ge=0.0, le=100000.0),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.variance_investigation_service import detect_mv_anomalies_robust

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    enforce_country_scope(actor, country)
    return detect_mv_anomalies_robust(period=period, materiality_usd=materiality_usd, scope=financial_scope(actor, country), persist=True)


@v1_router.post("/manufacturing-variance/investigations/run")
def v1_mv_run_investigation(req: MvInvestigateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.finance.variance_investigation_service import run_automated_variance_investigation

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, req.country)
    return run_automated_variance_investigation(
        actor=actor,
        period=req.period,
        product_ipc=req.product_ipc,
        material_ipc=req.material_ipc,
        order_id=req.order_id,
        country=req.country,
        trigger_id=req.trigger_id,
        decomposition_mode=req.decomposition_mode,
        variance_basis=req.variance_basis,
        display_currency=req.currency,
        scope=sc,
        persist=True,
    )


@v1_router.get("/manufacturing-variance/investigations")
def v1_mv_list_investigations(
    period: str = Query(default="2025-12"),
    limit: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.variance_investigation_service import list_mv_investigations

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    return list_mv_investigations(actor=actor, period=period, limit=limit)


@v1_router.get("/manufacturing-variance/investigations/{investigation_id}")
def v1_mv_get_investigation(investigation_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.finance.variance_investigation_service import get_mv_investigation

    require_any_permission(actor, "manufacturing.variance.read", "financial.normalization.read")
    try:
        res = get_mv_investigation(actor=actor, investigation_id=investigation_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    if not res:
        raise HTTPException(status_code=404, detail=f"Investigation {investigation_id} not found")
    return res


@v1_router.post("/manufacturing-variance/investigations/{investigation_id}/review")
def v1_mv_review_investigation(
    investigation_id: str,
    req: MvReviewRequest,
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.finance.variance_investigation_service import record_mv_review_decision

    require_any_permission(actor, "manufacturing.variance.read", "financial.exception.assign")
    try:
        return record_mv_review_decision(
            actor=actor,
            investigation_id=investigation_id,
            decision_type=req.decision_type,
            comment=req.comment,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@v1_router.post("/manufacturing-variance/triggers/dispatch")
def v1_mv_dispatch_trigger(req: MvTriggerDispatchRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.workflows.trigger_engine import dispatch_mv_event

    require_any_permission(actor, "manufacturing.variance.read", "financial.exception.assign", "financial.normalization.read")
    enforce_country_scope(actor, req.country)
    return dispatch_mv_event(
        event_type=req.event_type,
        period=req.period,
        actor=actor,
        country=req.country,
        auto_investigate=req.auto_investigate,
    )


@v1_router.get("/manufacturing-variance/export")
def v1_mv_export(
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    product_ipc: Optional[str] = Query(default=None),
    material_ipc: Optional[str] = Query(default=None),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
):
    from fastapi.responses import Response
    from app.domains.finance.variance_investigation_service import export_mv_csv

    require_any_permission(actor, "manufacturing.variance.read", "financial.report.export", "financial.normalization.read")
    enforce_country_scope(actor, country)
    csv_text = export_mv_csv(
        period=period,
        country=country,
        product_ipc=product_ipc,
        material_ipc=material_ipc,
        display_currency=currency,
        scope=financial_scope(actor, country),
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="manufacturing_variance_{period}.csv"'},
    )


# --- Standard COGS Normalization Workspace & Phase Transition Intelligence Endpoints ---

class CogsRunCreateRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class CogsRunReviewRequest(BaseModel):
    action: str = "SUBMIT"
    comment: str = ""


class CogsExceptionActionRequest(BaseModel):
    period: str = "2025-12"
    product_ipc: str
    action: str = "ESCALATE"
    title: str = ""
    detail: str = ""


class PhaseWhatIfRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    consumption_multiplier: float = 1.0
    demand_multiplier: float = 1.0
    additional_tp_markup_pct: float = 0.0
    lead_time_delta_days: int = 0


class PhaseParallelRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"


class PhaseTransitionSubmitRequest(BaseModel):
    country: str
    proposed_effective_period: str
    reason: str
    period: str = "2025-12"


class PhaseTransitionDecideRequest(BaseModel):
    decision: str = "APPROVE"
    comment: str = ""


@v1_router.get("/cogs-workspace/overview")
def v1_cogs_workspace_overview(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    product_ipc: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.normalization.cogs_workspace_service import get_cogs_workspace_overview

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    cache_key = (
        period, country, currency, product_ipc,
        actor.role_id, tuple(sorted(sc.entities)) if sc else None, tuple(sorted(sc.plants)) if sc else None,
    )
    return cached_read(
        "cogs_overview",
        cache_key,
        lambda: get_cogs_workspace_overview(
            actor=actor, period=period, country=country, currency=currency, product_ipc=product_ipc, scope=sc,
        ),
    )


@v1_router.post("/cogs-workspace/runs")
def v1_cogs_workspace_run(req: CogsRunCreateRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.cogs_workspace_service import execute_cogs_normalization_run

    require_any_permission(actor, "financial.normalization.calculate", "financial.normalization.read")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=None if req.country == "ALL" else req.country)
    try:
        return execute_cogs_normalization_run(
            actor=actor, period=req.period, country=req.country, currency=req.currency, scope=sc,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/cogs-workspace/runs/{run_id}/review")
def v1_cogs_workspace_run_review(run_id: str, req: CogsRunReviewRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.cogs_workspace_service import submit_or_approve_cogs_run

    require_any_permission(actor, "financial.normalization.read", "financial.normalization.approve", "financial.exception.assign")
    try:
        return submit_or_approve_cogs_run(actor=actor, run_id=run_id, action=req.action, comment=req.comment)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/cogs-workspace/products/{ipc}/details")
def v1_cogs_workspace_product_details(
    ipc: str,
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.normalization.cogs_workspace_service import get_cogs_product_investigation

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    try:
        return get_cogs_product_investigation(actor=actor, ipc=ipc, period=period, country=country, currency=currency, scope=sc)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@v1_router.post("/cogs-workspace/exceptions/act")
def v1_cogs_workspace_exception_act(req: CogsExceptionActionRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.cogs_workspace_service import act_on_cogs_exception

    require_any_permission(actor, "financial.exception.assign", "financial.normalization.read")
    return act_on_cogs_exception(actor=actor, **req.model_dump())


@v1_router.get("/cogs-workspace/phase-transition")
def v1_cogs_phase_transition_intel(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.normalization.phase_transition_service import evaluate_phase_transition_intelligence

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    cache_key = (
        period, country,
        tuple(sorted(sc.entities)) if sc else None, tuple(sorted(sc.plants)) if sc else None,
    )
    return cached_read(
        "cogs_phase_transition",
        cache_key,
        lambda: evaluate_phase_transition_intelligence(period=period, country=country, scope=sc),
    )


@v1_router.post("/cogs-workspace/phase-transition/what-if")
def v1_cogs_phase_what_if(req: PhaseWhatIfRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.phase_transition_service import simulate_transition_what_if

    require_any_permission(actor, "financial.normalization.read", "optimization.scenario.compare")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=None if req.country == "ALL" else req.country)
    return simulate_transition_what_if(
        period=req.period,
        country=req.country,
        consumption_multiplier=req.consumption_multiplier,
        demand_multiplier=req.demand_multiplier,
        additional_tp_markup_pct=req.additional_tp_markup_pct,
        lead_time_delta_days=req.lead_time_delta_days,
        scope=sc,
    )


@v1_router.post("/cogs-workspace/phase-transition/compare-phases")
def v1_cogs_compare_phases(req: PhaseParallelRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.phase_transition_service import compare_phase1_vs_phase2_parallel

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=None if req.country == "ALL" else req.country)
    return compare_phase1_vs_phase2_parallel(period=req.period, country=req.country, scope=sc)


@v1_router.post("/cogs-workspace/phase-transition/submit")
def v1_cogs_phase_submit(req: PhaseTransitionSubmitRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.phase_transition_service import submit_phase_transition_request

    require_any_permission(actor, "financial.normalization.read", "financial.exception.assign")
    enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=req.country)
    try:
        return submit_phase_transition_request(
            actor=actor,
            country=req.country,
            proposed_effective_period=req.proposed_effective_period,
            reason=req.reason,
            period=req.period,
            scope=sc,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/cogs-workspace/phase-transition/{request_id}/decide")
def v1_cogs_phase_decide(request_id: str, req: PhaseTransitionDecideRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.normalization.phase_transition_service import decide_phase_transition_request

    require_permission(actor, "financial.normalization.approve")
    try:
        return decide_phase_transition_request(actor=actor, request_id=request_id, decision=req.decision, comment=req.comment)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/cogs-workspace/triggers/dispatch")
def v1_cogs_trigger_dispatch(
    event_type: str = Query(default="MANUAL_SYNC"),
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.trigger_engine import dispatch_cogs_event

    require_any_permission(actor, "financial.normalization.read", "financial.exception.assign")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return dispatch_cogs_event(event_type=event_type, period=period, country=country, actor=actor)


@v1_router.get("/cogs-workspace/export")
def v1_cogs_workspace_export(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
):
    from fastapi.responses import Response
    from app.domains.normalization.cogs_workspace_service import export_cogs_run_csv

    require_any_permission(actor, "financial.normalization.read", "financial.report.export")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    csv_txt = export_cogs_run_csv(actor=actor, period=period, country=country, currency=currency, scope=sc)
    return Response(
        content=csv_txt,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="cogs_normalization_{period}_{country}.csv"'},
    )


# --- Inventory & GIT Normalization & Intelligence Workspace ---


class InvRunRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"


class InvRunReviewRequest(BaseModel):
    action: str  # SUBMIT | APPROVE | REJECT
    comment: str = ""


class InvExceptionActionRequest(BaseModel):
    exception_id: str
    period: str = "2025-12"
    item_key: str
    category: str = "SOH_LAYER_ANOMALY"
    severity: str = "WARNING"
    action: str = "VALIDATE"
    assigned_to: Optional[str] = None
    comment: str = ""


class InvWhatIfRequest(BaseModel):
    period: str = "2025-12"
    country: str = "ALL"
    currency: str = "USD"
    consumption_multiplier: float = 1.0
    demand_multiplier: float = 1.0
    lead_time_delta_days: int = 0
    git_arrival_delay_days: int = 0
    future_tp_markup_pct: float = 0.0


@v1_router.get("/inventory-workspace/overview")
def v1_inv_workspace_overview(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.core.read_cache import cached_read
    from app.domains.inventory.inventory_workspace_service import get_inventory_workspace_overview

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    cache_key = (
        period, country, currency,
        actor.role_id, tuple(sorted(sc.entities)) if sc else None, tuple(sorted(sc.plants)) if sc else None,
    )
    return cached_read(
        "inv_overview",
        cache_key,
        lambda: get_inventory_workspace_overview(actor=actor, period=period, country=country, currency=currency, scope=sc),
    )


@v1_router.post("/inventory-workspace/runs")
def v1_inv_run_normalization(req: InvRunRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.inventory.inventory_workspace_service import run_inventory_normalization

    require_permission(actor, "financial.normalization.calculate")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=None if req.country == "ALL" else req.country)
    try:
        return run_inventory_normalization(actor=actor, period=req.period, country=req.country, currency=req.currency, scope=sc)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.post("/inventory-workspace/runs/{run_id}/review")
def v1_inv_review_run(run_id: str, req: InvRunReviewRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.inventory.inventory_workspace_service import review_inventory_run

    try:
        return review_inventory_run(actor=actor, run_id=run_id, action=req.action, comment=req.comment)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/inventory-workspace/materials/{ipc}/details")
def v1_inv_material_details(
    ipc: str,
    plant_id: Optional[str] = Query(default=None),
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_workspace_service import get_material_investigation

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    try:
        return get_material_investigation(ipc=ipc, plant_id=plant_id, period=period, currency=currency, scope=sc)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@v1_router.get("/inventory-workspace/git/{shipment_id}/details")
def v1_inv_git_details(
    shipment_id: str,
    period: str = Query(default="2025-12"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_workspace_service import get_git_shipment_investigation

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    try:
        return get_git_shipment_investigation(shipment_id=shipment_id, period=period, currency=currency)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@v1_router.post("/inventory-workspace/exceptions/act")
def v1_inv_exception_act(req: InvExceptionActionRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.inventory.inventory_workspace_service import act_on_inventory_exception

    require_any_permission(actor, "financial.exception.assign", "financial.normalization.calculate")
    try:
        return act_on_inventory_exception(
            actor=actor,
            exception_id=req.exception_id,
            period=req.period,
            item_key=req.item_key,
            category=req.category,
            severity=req.severity,
            action=req.action,
            assigned_to=req.assigned_to,
            comment=req.comment,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@v1_router.get("/inventory-workspace/outlook")
def v1_inv_outlook(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_outlook_service import get_inventory_exposure_outlook

    require_any_permission(actor, "financial.normalization.read", "optimization.scenario.compare", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    return get_inventory_exposure_outlook(period=period, country=country, currency=currency, scope=sc)


@v1_router.post("/inventory-workspace/outlook/what-if")
def v1_inv_outlook_what_if(req: InvWhatIfRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.inventory.inventory_outlook_service import simulate_inventory_outlook_what_if

    require_any_permission(actor, "financial.normalization.read", "optimization.scenario.compare")
    if req.country != "ALL":
        enforce_country_scope(actor, req.country)
    sc = financial_scope(actor, country=None if req.country == "ALL" else req.country)
    return simulate_inventory_outlook_what_if(
        period=req.period,
        country=req.country,
        currency=req.currency,
        consumption_multiplier=req.consumption_multiplier,
        demand_multiplier=req.demand_multiplier,
        lead_time_delta_days=req.lead_time_delta_days,
        git_arrival_delay_days=req.git_arrival_delay_days,
        future_tp_markup_pct=req.future_tp_markup_pct,
        scope=sc,
    )


@v1_router.post("/inventory-workspace/triggers/dispatch")
def v1_inv_trigger_dispatch(
    event_type: str = Query(default="MANUAL_SYNC"),
    period: str = Query(default="2025-12"),
    country: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.workflows.trigger_engine import dispatch_inventory_event

    require_any_permission(actor, "financial.normalization.read", "financial.exception.assign")
    if country and country != "ALL":
        enforce_country_scope(actor, country)
    return dispatch_inventory_event(event_type=event_type, period=period, country=country, actor=actor)


@v1_router.get("/inventory-workspace/export")
def v1_inv_workspace_export(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
):
    from fastapi.responses import Response
    from app.domains.inventory.inventory_workspace_service import export_inventory_run_csv

    require_any_permission(actor, "financial.normalization.read", "financial.report.export")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    csv_txt = export_inventory_run_csv(actor=actor, period=period, country=country, currency=currency, scope=sc)
    return Response(
        content=csv_txt,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="inventory_git_normalization_{period}_{country}.csv"'},
    )


# --- Lot-Level Inventory Movement, Allocation & Order Profitability Endpoints ---


class LotWhatIfAllocationRequest(BaseModel):
    ipc: str
    required_order_qty: Any
    lot_allocations: List[Dict[str, Any]]
    unit_selling_price: Optional[Any] = None
    plant_id: Optional[str] = None
    period: str = "2025-12"
    currency: str = "USD"


@v1_router.get("/inventory/overview-intelligence")
def v1_inv_overview_intelligence(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_lot_service import get_overview_movement_intelligence

    require_any_permission(actor, "financial.normalization.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    return get_overview_movement_intelligence(period=period, country=country, currency=currency, scope=sc)


@v1_router.get("/inventory/materials/{material_id}/lots")
def v1_inv_material_lots(
    material_id: str,
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_lot_service import get_inventory_lots_catalog

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    return get_inventory_lots_catalog(
        period=period,
        country=country,
        ipc=None if material_id.upper() == "ALL" else material_id,
        currency=currency,
        scope=sc,
    )


@v1_router.get("/inventory/materials/{material_id}/destinations")
def v1_inv_material_destinations(
    material_id: str,
    plant_id: Optional[str] = Query(default=None),
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.inventory_lot_service import get_material_destinations

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    return get_material_destinations(ipc=material_id, plant_id=plant_id, period=period, country=country, currency=currency, scope=sc)


@v1_router.get("/inventory/orders/{order_id}/lot-allocation")
def v1_inv_order_lot_allocation(
    order_id: str,
    period: str = Query(default="2025-12"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.order_profitability_service import get_order_lot_allocation_and_profitability

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "executive.overview.read")
    sc = financial_scope(actor)
    try:
        return get_order_lot_allocation_and_profitability(order_id=order_id, period=period, currency=currency, scope=sc)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@v1_router.post("/inventory/allocation-scenarios")
def v1_inv_allocation_scenarios(req: LotWhatIfAllocationRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    from app.domains.inventory.order_profitability_service import simulate_order_what_if_lots

    require_any_permission(actor, "financial.normalization.read", "optimization.scenario.compare")
    sc = financial_scope(actor)
    return simulate_order_what_if_lots(**req.model_dump(), scope=sc)


@v1_router.get("/inventory/profitability-forecast")
def v1_inv_profitability_forecast(
    period: str = Query(default="2025-12"),
    country: str = Query(default="ALL"),
    currency: str = Query(default="USD"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.inventory.order_profitability_service import get_profitability_and_destination_forecast

    require_any_permission(actor, "financial.normalization.read", "optimization.scenario.compare", "executive.overview.read")
    if country != "ALL":
        enforce_country_scope(actor, country)
    sc = financial_scope(actor, country=None if country == "ALL" else country)
    return get_profitability_and_destination_forecast(period=period, country=country, currency=currency, scope=sc)


@v1_router.get("/context/knowledge-graph/lots")
def v1_context_knowledge_graph_lots(
    material_id: Optional[str] = Query(default=None),
    order_id: Optional[str] = Query(default=None),
    period: str = Query(default="2025-12"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    from app.domains.context.knowledge_graph import build_lot_level_trace

    require_any_permission(actor, "financial.normalization.read", "traceability.material.read", "data.graph.diagnostics", "executive.overview.read")
    return build_lot_level_trace(material_id=material_id, order_id=order_id, period=period)
