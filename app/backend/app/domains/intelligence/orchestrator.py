"""Unified Multi-Specialist AI Orchestrator with Typed RBAC-Checked Tool Calling (Gemini + Offline Grounded)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel

from app.auth.rbac import ActorContext
from app.db.state2_db import DEFAULT_DB_PATH
from app.domains.finance.scope import restricted

_MAT_CODE_RE = re.compile(r"\b(?:DEMO-)?(?:RM|SEMI|IM|FG)-?\d+\b", re.IGNORECASE)
_PLANT_CODE_RE = re.compile(r"\bDEMO-P-[A-Z0-9]+\b", re.IGNORECASE)


class FlowTraceArgs(BaseModel):
    material_id: str = "DEMO-RM-001"
    direction: str = "forward"
    period: str = "2025-12"

TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "tool_semantic_query": {
        "description": "Query a governed financial metric (variance_total, cogs_phase1, cogs_phase2, soh_tp_reserve, country_net_tp, external_duties, ic_billing_volume) in target currency.",
        "required_permissions": ["financial.normalization.read", "financial.variance.read", "executive.overview.read"],
        "parameters": {"metric_id": "string", "period": "string", "target_currency": "string"},
    },
    "tool_master_precedence": {
        "description": "Resolve effective-dated transfer pricing rule L1>L2>L3 precedence and ambiguity checks for material & entity pair.",
        "required_permissions": ["tax.policy.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"material_id": "string", "material_group": "string", "supplying_entity": "string", "receiving_entity": "string", "as_of_date": "string"},
    },
    "tool_dynamic_ic_changes": {
        "description": "Detect intercompany markup shifts, missing D12 rules, and unmapped E01 IC materials in a period.",
        "required_permissions": ["tax.policy.read", "traceability.material.read", "financial.normalization.read"],
        "parameters": {"period": "string"},
    },
    "tool_variance_investigation": {
        "description": "Retrieve GL 4010000 variance tie-out (with computed_vs_gl_diff) plus statistical MAD anomaly outliers.",
        "required_permissions": ["financial.variance.read", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "plant_id": "string"},
    },
    "tool_ck13n_cost_drilldown": {
        "description": "Inspect CK13N multi-level D05 standard cost components and sub-assembly rollups.",
        "required_permissions": ["financial.variance.read", "financial.normalization.read", "traceability.material.read"],
        "parameters": {"parent_ipc": "string", "plant_id": "string", "period": "string"},
    },
    "tool_cogs_normalization": {
        "description": "Compute COGS Phase 1 (ACC vs ref window), Phase 2 consumption, R12 old-price exclusions, R13 transition & R14 BOM shadow.",
        "required_permissions": ["financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string"},
    },
    "tool_inventory_comparison": {
        "description": "Compare closing SOH TP premium reserve dynamically across FIFO, Weighted Average, and analytical LIFO.",
        "required_permissions": ["financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string"},
    },
    "tool_flow_trace": {
        "description": "Trace multi-level forward or backward RM->SEMI->FG product flows using NetworkX directed lineage graph.",
        "required_permissions": ["traceability.material.read", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"material_id": "string", "direction": "string", "period": "string"},
    },
    "tool_country_bridge": {
        "description": "Compute Reported vs Normalized country profit bridge under OFFICIAL, HISTORICAL_FIXED_MARGIN (ID 7.4%), or PROPOSED_FIXED_MARGIN_SCENARIO.",
        "required_permissions": ["financial.country_performance.read"],
        "excluded_personas": ["supply_chain"],
        "parameters": {"period": "string", "allocation_mode": "string"},
    },
    "tool_policy_rag_search": {
        "description": "Search approved D24 policy clauses & deterministic R01-R30 business rules using Hybrid BM25+Vector+Graph RAG (RBAC-filtered).",
        "required_permissions": ["tax.policy.read", "financial.normalization.read", "traceability.material.read", "executive.overview.read", "ai.assistant.ask"],
        "parameters": {"query": "string", "top_k": "integer"},
    },
    "tool_forecast_scenario": {
        "description": "Run leak-free predictive demand & COGS/SOH realization forecast with WAPE/MAE backtest and 95% confidence intervals.",
        "required_permissions": ["optimization.scenario.compare", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "tp_shock_pct": "number", "demand_multiplier": "number"},
    },
    "tool_route_optimizer": {
        "description": "Solve constrained after-tax intercompany supply route optimization over E15, D26 tax/tariffs, D27 demand & D28 capacities.",
        "required_permissions": ["optimization.scenario.compare", "tax.scenario.evaluate", "executive.overview.read"],
        "parameters": {"period": "string", "demand_scale": "number", "thailand_tax_override_pct": "number"},
    },
    "tool_mv_attribution_breakdown": {
        "description": "TP Attribution Agent: Separate TP markup variance vs underlying supplier cost, consumption, FX, work-centre & unexplained variance.",
        "required_permissions": ["manufacturing.variance.read", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "product_ipc": "string", "material_ipc": "string", "country": "string", "decomposition_mode": "string"},
    },
    "tool_mv_product_impact": {
        "description": "Product Traceability Agent: Identify affected finished products & contributing raw/semi materials without double-counting shared intermediates.",
        "required_permissions": ["manufacturing.variance.read", "financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"period": "string", "product_ipc": "string", "country": "string"},
    },
    "tool_mv_anomaly_scan": {
        "description": "Variance Investigation Agent: Detect robust MAD/percentile manufacturing variance anomalies and unexplained gaps in scope.",
        "required_permissions": ["manufacturing.variance.read", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "country": "string", "materiality_usd": "number"},
    },
    "tool_mv_run_investigation": {
        "description": "Manufacturing Variance Orchestrator & Validation Agent: Run 8-section cross-SAP automated investigation & verify GL 4010000 + product tie-out.",
        "required_permissions": ["manufacturing.variance.read", "financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "product_ipc": "string", "material_ipc": "string", "order_id": "string", "country": "string"},
    },
    "tool_cogs_workspace_status": {
        "description": "COGS Normalization Agent: Retrieve applicable approved country phase policy, eligibility counts, readiness checks & latest normalization run totals.",
        "required_permissions": ["financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "country": "string"},
    },
    "tool_cogs_product_deep_dive": {
        "description": "Product Traceability & TP Attribution Agent: Inspect individual product ACC baseline/current math, non-TP cost drivers, BOM materials & 6-stage lifecycle.",
        "required_permissions": ["financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"period": "string", "product_ipc": "string", "country": "string"},
    },
    "tool_phase_transition_intelligence": {
        "description": "Phase Transition Agent: Assess purchase stabilization, separate RM/SEMI/FG turnover indicators, delaying materials, forecast transition window & parallel Phase 1 vs Phase 2 comparison.",
        "required_permissions": ["financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "country": "string", "compare_parallel": "boolean", "demand_multiplier": "number"},
    },
    "tool_inv_workspace_status": {
        "description": "Inventory & Cost-Layer Intelligence Agent: Summarize SOH/GIT closing value, FIFO vs documented TP reserve, mutually exclusive RM/SEMI/FG/GIT breakdown, roll-forward reconciliation & priority exceptions.",
        "required_permissions": ["financial.normalization.read", "executive.overview.read"],
        "parameters": {"period": "string", "country": "string", "currency": "string"},
    },
    "tool_inv_material_deep_dive": {
        "description": "Historical Pricing & Reconciliation Agent: Inspect mixed old/new layers, FIFO vs MWA simulation spread, historical price reconstruction formula, effective-dated D12 rule precedence & BOM traceability.",
        "required_permissions": ["financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"ipc": "string", "plant_id": "string", "period": "string", "currency": "string"},
    },
    "tool_inv_git_investigation": {
        "description": "GIT Cutoff & Ownership Agent: Inspect in-transit shipments for partial receipts, Incoterm title transfer, cutoff exceptions & duplicate SOH+GIT booking risk.",
        "required_permissions": ["financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"shipment_id": "string", "period": "string", "country": "string", "currency": "string"},
    },
    "tool_inv_exposure_outlook": {
        "description": "Aging & Exposure Horizon Agent: Provide 6-stage product lifecycle, slow-turnover contributors, and future inventory TP exposure runoff vs COGS timing forecast.",
        "required_permissions": ["financial.normalization.read", "optimization.scenario.compare", "executive.overview.read"],
        "parameters": {"period": "string", "country": "string", "currency": "string", "consumption_multiplier": "number"},
    },
    "tool_inv_lot_destinations": {
        "description": "Inventory Lot & Destination Agent: Retrieve physical inventory lots across supplying entities/costs, multi-source cost spreads, and 3-mode destinations (Actual, Confirmed, Expected Mfg/IC/External/Unallocated).",
        "required_permissions": ["financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"ipc": "string", "period": "string", "country": "string", "currency": "string"},
    },
    "tool_inv_order_profitability": {
        "description": "Order Lot Allocation & Profitability Agent: Inspect contributing lots (% lot used & % order fulfilled), reported vs analytical lot profitability, TP vs Non-TP attribution, multi-level genealogy & local vs group recognition.",
        "required_permissions": ["financial.normalization.read", "traceability.material.read", "executive.overview.read"],
        "parameters": {"order_id": "string", "period": "string", "currency": "string"},
    },
}


def is_tool_authorized(actor: ActorContext, tool_name: str) -> bool:
    spec = TOOL_SPECS.get(tool_name)
    if not spec:
        return False
    if actor.persona_key in spec.get("excluded_personas", []):
        return False
    return any(actor.has_permission(p) for p in spec["required_permissions"])


def execute_rbac_tool(
    tool_name: str,
    args: Dict[str, Any],
    *,
    actor: ActorContext,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute one typed specialist tool strictly inside the actor's RBAC permissions & geography."""
    spec = TOOL_SPECS.get(tool_name)
    if not spec:
        return {"tool": tool_name, "status": "UNKNOWN_TOOL", "error": f"Unknown tool '{tool_name}'."}

    if not is_tool_authorized(actor, tool_name):
        return {
            "tool": tool_name,
            "status": "RBAC_TOOL_DENIED",
            "error": f"Role '{actor.role}' lacks permission ({spec['required_permissions']}) to invoke '{tool_name}'.",
        }

    period = str(args.get("period") or "2025-12")
    try:
        if tool_name == "tool_semantic_query":
            from app.domains.context.semantic_model import execute_governed_semantic_query
            return {"tool": tool_name, "status": "OK", "data": execute_governed_semantic_query(
                metric_id=str(args.get("metric_id") or "variance_total"),
                period=period,
                target_currency=str(args.get("target_currency") or "USD"),
                db_path=db_path,
            )}
        if tool_name == "tool_master_precedence":
            from app.domains.master.service import resolve_tp_rule_precedence
            return {"tool": tool_name, "status": "OK", "data": resolve_tp_rule_precedence(
                material_id=str(args.get("material_id") or "DEMO-RM-001"),
                material_group=args.get("material_group") or "05",
                supplying_entity=str(args.get("supplying_entity") or "DEMO-E-NL"),
                receiving_entity=str(args.get("receiving_entity") or "DEMO-E-ID"),
                as_of_date=str(args.get("as_of_date") or f"{period}-15"),
                db_path=db_path,
            )}
        if tool_name == "tool_dynamic_ic_changes":
            from app.domains.master.service import classify_tp_relevant_materials, detect_dynamic_ic_changes
            chg = detect_dynamic_ic_changes(period=period, db_path=db_path)
            cls_res = classify_tp_relevant_materials(period=period, route_low_confidence=False, db_path=db_path)
            return {"tool": tool_name, "status": "OK", "data": chg | {"auto_identification_rate_pct": cls_res["auto_identification_rate_pct"], "r36_review_queue_count": cls_res["r36_review_queue_count"]}}
        if tool_name == "tool_variance_investigation":
            from app.domains.finance.variance_engine import compute_period_manufacturing_variance, detect_variance_anomalies
            from app.domains.finance.scope import financial_scope
            sc = financial_scope(actor, db_path=db_path)
            v = compute_period_manufacturing_variance(scope=sc, period=period, plant_id=args.get("plant_id"), persist=False, db_path=db_path)
            a = detect_variance_anomalies(period=period, top_k=5, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "computed_total_variance": v["computed_total_variance"],
                    "gl_4010000_total": v["gl_4010000_total"],
                    "computed_vs_gl_diff": v["computed_vs_gl_diff"],
                    "categories": v["categories"],
                    "top_anomalies": a["anomalies"][:3],
                },
            }
        if tool_name == "tool_ck13n_cost_drilldown":
            from app.domains.context.knowledge_graph import ck13n_cost_component_drilldown
            return {"tool": tool_name, "status": "OK", "data": ck13n_cost_component_drilldown(
                parent_ipc=str(args.get("parent_ipc") or "DEMO-FG-001"),
                plant_id=args.get("plant_id"),
                period=period,
                db_path=db_path,
            )}
        if tool_name == "tool_cogs_normalization":
            from app.domains.normalization.cogs_engine import compute_cogs_normalization
            from app.domains.finance.scope import financial_scope
            sc = financial_scope(actor, db_path=db_path)
            c = compute_cogs_normalization(scope=sc, period=period, persist=False, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "phase1_acc_total": c["phase1_acc_total"],
                    "phase2_consumption_total": c["phase2_consumption_total"],
                    "lifecycle_breakdown": c["lifecycle_breakdown"],
                    "r12_old_price_excluded_amount": c["r12_old_price_excluded_amount"],
                    "bom_shadow_count": len(c.get("bom_shadow_samples", [])),
                },
            }
        if tool_name == "tool_inventory_comparison":
            from app.domains.inventory.service import detect_inventory_exceptions_and_exclusions, get_inventory_intelligence
            from app.domains.finance.scope import financial_scope
            sc = financial_scope(actor, db_path=db_path)
            inv = get_inventory_intelligence(scope=sc, period=period, method="FIFO", persist=False, db_path=db_path)
            exc = detect_inventory_exceptions_and_exclusions(period=period, route_to_e06=False, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "soh_total_value": inv["soh_total_value"],
                    "soh_tp_premium_reserve_fifo": inv["soh_tp_premium_reserve"],
                    "method_comparison": inv["method_comparison"],
                    "git_total_value": inv["git_total_value"],
                    "r19_exception_count": exc["exception_count"],
                },
            }
        if tool_name == "tool_flow_trace":
            from app.domains.lineage.service import compute_trace_coverage_and_value_propagation, trace_product_flow
            targs = FlowTraceArgs(
                material_id=str(args.get("material_id") or "DEMO-RM-001"),
                direction=str(args.get("direction") or "forward"),
                period=period,
            )
            t = trace_product_flow(
                material_id=targs.material_id,
                direction=targs.direction,
                period=targs.period,
                db_path=db_path,
            )
            cov = compute_trace_coverage_and_value_propagation(period=period, db_path=db_path)
            summ = t.get("summary") or {}
            nodes = t.get("nodes") or []
            plants = sorted({str(n.get("plant_id")) for n in nodes if n.get("plant_id")})
            countries = sorted({str(n.get("country")) for n in nodes if n.get("country")})
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "material_id": t.get("material_id", targs.material_id),
                    "direction": t.get("direction", targs.direction),
                    "node_count": int(summ.get("total_nodes", len(nodes))),
                    "edge_count": int(summ.get("total_edges", len(t.get("edges") or []))),
                    "max_mfg_depth": int(summ.get("max_mfg_stages", summ.get("max_manufacturing_depth", 0))),
                    "ic_transfer_count": int(summ.get("transfer_edge_count", summ.get("intercompany_transfer_count", 0))),
                    "mfg_relationship_count": int(summ.get("mfg_edge_count", summ.get("manufacturing_relationship_count", 0))),
                    "affected_plants": plants,
                    "affected_countries": countries,
                    "granularity": t.get("trace_granularity", "MATERIAL_LOCATION_DEPENDENCY"),
                    "r23_trace_coverage_pct": cov["trace_coverage_pct"],
                    "unexplained_amount_usd": cov["unexplained_amount_usd"],
                },
            }
        if tool_name == "tool_country_bridge":
            if restricted(actor):
                return {"tool": tool_name, "status": "RBAC_TOOL_DENIED", "error": "Scoped entity user cannot access global consolidation bridge."}
            from app.domains.finance.country_engine import compute_country_profitability_bridge, detect_country_adjustment_anomalies
            mode = str(args.get("allocation_mode") or "OFFICIAL")
            cb = compute_country_profitability_bridge(period=period, allocation_mode=mode, persist=False, db_path=db_path)
            anom = detect_country_adjustment_anomalies(anchor_period=period, db_path=db_path)
            rows = [r for r in cb["country_rows"] if actor.is_country_allowed(r["country"])]
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "allocation_mode": cb["allocation_mode"],
                    "country_rows": rows,
                    "group_totals": cb["group_totals"] if actor.is_global_countries() else None,
                    "bearing_attributions": cb.get("bearing_attributions", []),
                    "uc6_anomalies": anom["anomalies"][:3],
                },
            }
        if tool_name == "tool_policy_rag_search":
            from app.domains.context.hybrid_rag import hybrid_retrieve_context
            rag = hybrid_retrieve_context(query=str(args.get("query") or "markup FIFO fixed margin"), top_k=int(args.get("top_k") or 4), persona_key=actor.persona_key, db_path=db_path)
            return {"tool": tool_name, "status": "OK", "data": rag["results"]}
        if tool_name == "tool_forecast_scenario":
            from app.domains.planning.forecast_engine import generate_tp_impact_forecast, predict_markup_flow_through_timing
            fc = generate_tp_impact_forecast(
                period=period,
                tp_shock_pct=float(args.get("tp_shock_pct") or 0.0),
                demand_multiplier=float(args.get("demand_multiplier") or 1.0),
                db_path=db_path,
            )
            ft = predict_markup_flow_through_timing(period=period, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "model_selected": fc["model_selected"],
                    "leaderboard": fc["backtest_summary"]["leaderboard"][:2],
                    "forecast_horizon": fc["forecast_horizon"],
                    "flow_through_median_period": ft["median_cogs_realization_period"],
                    "flow_through_dio_days": ft["estimated_dio_days"],
                },
            }
        if tool_name == "tool_route_optimizer":
            from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization
            opt = solve_after_tax_route_optimization(
                period=period,
                demand_scale=float(args.get("demand_scale") or 1.0),
                thailand_tax_override_pct=args.get("thailand_tax_override_pct"),
                db_path=db_path,
            )
            return {
                "tool": tool_name,
                "status": "OK",
                "data": {
                    "solver_status": opt["solver_status"],
                    "baseline_after_tax": opt["baseline_financials"]["after_tax_profit_usd"],
                    "optimal_after_tax": opt["optimal_financials"]["after_tax_profit_usd"],
                    "uplift_usd": opt["after_tax_profit_uplift_usd"],
                    "binding_constraints": opt["binding_constraints"][:3],
                },
            }
        if tool_name == "tool_mv_attribution_breakdown":
            from app.domains.finance.scope import financial_scope
            from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
            sc = financial_scope(actor, country=args.get("country"), db_path=db_path)
            mv = build_period_variance_attribution(
                period=period,
                product_ipc=args.get("product_ipc"),
                material_ipc=args.get("material_ipc"),
                country=args.get("country"),
                decomposition_mode=args.get("decomposition_mode"),
                scope=sc,
                db_path=db_path,
            )
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "TP Attribution Agent",
                "data": {
                    "summary": mv["summary"],
                    "breakdown": mv["breakdown"],
                    "governance": mv["governance"],
                    "reconciliation": mv["reconciliation"],
                },
            }
        if tool_name == "tool_mv_product_impact":
            from app.domains.finance.scope import financial_scope
            from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
            sc = financial_scope(actor, country=args.get("country"), db_path=db_path)
            mv = build_period_variance_attribution(
                period=period, product_ipc=args.get("product_ipc"), country=args.get("country"), scope=sc, db_path=db_path,
            )
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Product Traceability Agent",
                "data": {
                    "affected_products": mv["affected_products"][:6],
                    "affected_materials": mv["affected_materials"][:6],
                    "non_double_counting_verified": mv["reconciliation"]["product_tieout_verified"],
                    "unallocated_semi_stock": mv["reconciliation"]["unallocated_semi_stock"],
                },
            }
        if tool_name == "tool_mv_anomaly_scan":
            from app.domains.finance.scope import financial_scope
            from app.domains.finance.variance_investigation_service import detect_mv_anomalies_robust
            sc = financial_scope(actor, country=args.get("country"), db_path=db_path)
            res = detect_mv_anomalies_robust(
                period=period,
                materiality_usd=float(args.get("materiality_usd") or 500.0),
                scope=sc,
                persist=False,
                db_path=db_path,
            )
            return {"tool": tool_name, "status": "OK", "agent": "Variance Investigation Agent", "data": res}
        if tool_name == "tool_mv_run_investigation":
            from app.domains.finance.scope import financial_scope
            from app.domains.finance.variance_investigation_service import run_automated_variance_investigation
            sc = financial_scope(actor, country=args.get("country"), db_path=db_path)
            inv = run_automated_variance_investigation(
                actor=actor,
                period=period,
                product_ipc=args.get("product_ipc"),
                material_ipc=args.get("material_ipc"),
                order_id=args.get("order_id"),
                country=args.get("country"),
                scope=sc,
                persist=False,
                db_path=db_path,
            )
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Manufacturing Variance Orchestrator & Financial Validation Agent",
                "data": {
                    "investigation_id": inv["investigation_id"],
                    "status": inv["status"],
                    "confidence_level": inv["confidence_level"],
                    "headline": inv["sections"]["A_summary"]["headline"],
                    "checks": inv["sections"]["F_reconciliation_checks"],
                    "gaps": inv["sections"]["G_confidence_and_gaps"]["gaps"],
                    "agent_trace": inv["agent_trace"],
                },
            }
        if tool_name == "tool_cogs_workspace_status":
            from app.domains.finance.scope import financial_scope
            from app.domains.normalization.cogs_workspace_service import get_cogs_workspace_overview
            ctry = str(args.get("country") or "ALL")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            ov = get_cogs_workspace_overview(actor=actor, period=period, country=ctry, scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "COGS Normalization Agent",
                "data": {
                    "country": ov["country"],
                    "active_phase": ov["policy"]["active_phase"],
                    "policy_version": ov["policy"]["policy_version"],
                    "reference_period": f"{ov['policy'].get('reference_period_start')}..{ov['policy'].get('reference_period_end')}",
                    "reason": ov["policy"]["reason"],
                    "eligibility": ov["eligibility_summary"],
                    "ai_recommendation": ov["ai_recommendation"]["headline"],
                    "estimated_phase2_window": ov["phase_transition_preview"]["estimated_window"],
                    "latest_run": ov["latest_run"]["run_id"] if ov.get("latest_run") else None,
                },
            }
        if tool_name == "tool_cogs_product_deep_dive":
            from app.domains.finance.scope import financial_scope
            from app.domains.normalization.cogs_workspace_service import get_cogs_product_investigation
            ctry = str(args.get("country") or "ALL")
            ipc = str(args.get("product_ipc") or "DEMO-FG-001")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            inv = get_cogs_product_investigation(actor=actor, ipc=ipc, period=period, country=ctry, scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Product Traceability & TP Attribution Agent",
                "data": {
                    "summary": inv["A_summary"],
                    "phase_evidence": {k: v for k, v in inv["B_phase_evidence"].items() if k != "acc_history"},
                    "tp_attribution": inv["C_tp_attribution"],
                    "top_contributing_materials": inv["D_material_traceability"]["nodes"][:5],
                    "lifecycle": inv["E_financial_lifecycle"],
                },
            }
        if tool_name == "tool_phase_transition_intelligence":
            from app.domains.finance.scope import financial_scope
            from app.domains.normalization.phase_transition_service import compare_phase1_vs_phase2_parallel, evaluate_phase_transition_intelligence, simulate_transition_what_if
            ctry = str(args.get("country") or "TH")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            intel = evaluate_phase_transition_intelligence(period=period, country=ctry, scope=sc, db_path=db_path)
            out: Dict[str, Any] = {
                "summary": intel["summary"],
                "purchase_stabilization": {k: v for k, v in intel["purchase_stabilization"].items() if k != "monthly_purchase_trend"},
                "turnover_indicators": intel["turnover_indicators"],
                "top_delaying_materials": intel["delaying_materials"][:4],
                "model_selected": intel["forecast"]["model_selected"],
            }
            if args.get("compare_parallel"):
                out["parallel_comparison"] = compare_phase1_vs_phase2_parallel(period=period, country=ctry, scope=sc, db_path=db_path)
            if args.get("demand_multiplier") and float(args["demand_multiplier"]) != 1.0:
                out["what_if"] = simulate_transition_what_if(period=period, country=ctry, demand_multiplier=float(args["demand_multiplier"]), scope=sc, db_path=db_path)
            return {"tool": tool_name, "status": "OK", "agent": "Phase Transition Agent", "data": out}
        if tool_name == "tool_inv_workspace_status":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.inventory_workspace_service import get_inventory_workspace_overview
            ctry = str(args.get("country") or "ALL")
            curr = str(args.get("currency") or "USD")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            ov = get_inventory_workspace_overview(actor=actor, period=period, country=ctry, currency=curr, scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Inventory & Cost-Layer Intelligence Agent",
                "data": {
                    "period": ov["period"],
                    "country": ov["country"],
                    "currency": ov["currency"],
                    "approved_method": ov["policy"].get("approved_method"),
                    "summary": ov["summary"],
                    "categories": ov["categories"],
                    "roll_forward": ov["roll_forward"],
                    "reconciliation": ov["reconciliation"],
                    "top_materials": ov["soh_materials"][:5],
                    "exception_summary": ov["exception_summary"],
                    "ai_findings": ov["ai_findings"],
                },
            }
        if tool_name == "tool_inv_material_deep_dive":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.inventory_workspace_service import get_inventory_workspace_overview, get_material_investigation
            ipc = str(args.get("ipc") or args.get("material_id") or "")
            if not ipc:
                ov = get_inventory_workspace_overview(actor=actor, period=period, country="ALL", db_path=db_path)
                ipc = ov["soh_materials"][0]["ipc"] if ov.get("soh_materials") else "DEMO-RM-025"
            sc = financial_scope(actor, db_path=db_path)
            inv = get_material_investigation(ipc=ipc, plant_id=args.get("plant_id"), period=period, currency=str(args.get("currency") or "USD"), scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Historical Pricing & Reconciliation Agent",
                "data": {
                    "ipc": inv["ipc"],
                    "material_name": inv["material_name"],
                    "plant_id": inv["plant_id"],
                    "mixed_layer_summary": inv["mixed_layer_summary"],
                    "costing_method_comparison": inv["costing_method_comparison"],
                    "historical_price_reconstruction": inv["historical_price_reconstruction"],
                    "active_rule": inv["pricing_rule_precedence"]["active_rule"],
                    "ai_explanation": inv["sections"]["7_ai_explanation"],
                },
            }
        if tool_name == "tool_inv_git_investigation":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.inventory_workspace_service import get_git_shipment_investigation, get_inventory_workspace_overview
            ctry = str(args.get("country") or "ALL")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            sid = args.get("shipment_id")
            if sid:
                det = get_git_shipment_investigation(shipment_id=str(sid), period=period, currency=str(args.get("currency") or "USD"), db_path=db_path)
                return {"tool": tool_name, "status": "OK", "agent": "GIT Cutoff & Ownership Agent", "data": det}
            ov = get_inventory_workspace_overview(actor=actor, period=period, country=ctry, scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "GIT Cutoff & Ownership Agent",
                "data": {
                    "period": period,
                    "git_closing_value": ov["summary"]["git_closing_value"],
                    "git_tp_reserve": ov["summary"]["git_tp_reserve"],
                    "git_shipment_count": ov["summary"]["git_shipment_count"],
                    "shipments": ov["git_shipments"][:8],
                },
            }
        if tool_name == "tool_inv_exposure_outlook":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.inventory_outlook_service import get_inventory_exposure_outlook, simulate_inventory_outlook_what_if
            ctry = str(args.get("country") or "ALL")
            curr = str(args.get("currency") or "USD")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            out = get_inventory_exposure_outlook(period=period, country=ctry, currency=curr, scope=sc, db_path=db_path)
            if args.get("consumption_multiplier") and float(args["consumption_multiplier"]) != 1.0:
                out["what_if"] = simulate_inventory_outlook_what_if(period=period, country=ctry, currency=curr, consumption_multiplier=float(args["consumption_multiplier"]), scope=sc, db_path=db_path)
            return {"tool": tool_name, "status": "OK", "agent": "Aging & Exposure Horizon Agent", "data": {
                "lifecycle_stages": out["lifecycle_stages"],
                "forecast_credibility": out["forecast_credibility"],
                "forecast_series": out["forecast_series"],
                "slow_turnover_contributors": out["slow_turnover_contributors"][:6],
            }}
        if tool_name == "tool_inv_lot_destinations":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.inventory_lot_service import get_inventory_lots_catalog, get_material_destinations, get_overview_movement_intelligence
            ctry = str(args.get("country") or "ALL")
            curr = str(args.get("currency") or "USD")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            ipc = str(args.get("ipc") or args.get("material_id") or "")
            if ipc and not ipc.startswith("DEMO-"):
                ipc = f"DEMO-{ipc}"
            ov_int = get_overview_movement_intelligence(period=period, country=ctry, currency=curr, scope=sc, db_path=db_path)
            target_ipc = ipc or ov_int.get("top_material_ipc") or "DEMO-RM-025"
            dest = get_material_destinations(ipc=target_ipc, period=period, country=ctry, currency=curr, scope=sc, db_path=db_path)
            lots = get_inventory_lots_catalog(period=period, country=ctry, ipc=target_ipc, currency=curr, scope=sc, db_path=db_path)
            return {
                "tool": tool_name,
                "status": "OK",
                "agent": "Inventory Normalization Agent",
                "data": {
                    "overview_intelligence": ov_int,
                    "material_summary": lots["material_summaries"][:3],
                    "lot_count": lots["total_lots"],
                    "lots_sample": lots["lots"][:6],
                    "current_stock_summary": dest["current_stock_summary"],
                    "expected_destinations": dest["expected_movements"]["buckets"],
                    "actual_movements_summary": [
                        {k: v for k, v in b.items() if k != "orders"} for b in dest["actual_movements"]["buckets"]
                    ],
                },
            }
        if tool_name == "tool_inv_order_profitability":
            from app.domains.finance.scope import financial_scope
            from app.domains.inventory.order_profitability_service import get_order_lot_allocation_and_profitability, get_profitability_and_destination_forecast
            ctry = str(args.get("country") or "ALL")
            curr = str(args.get("currency") or "USD")
            sc = financial_scope(actor, country=None if ctry == "ALL" else ctry, db_path=db_path)
            oid = str(args.get("order_id") or "")
            if oid:
                res = get_order_lot_allocation_and_profitability(order_id=oid, period=period, currency=curr, scope=sc, db_path=db_path)
                return {"tool": tool_name, "status": "OK", "agent": "Profitability & Genealogy Agent", "data": res}
            fc = get_profitability_and_destination_forecast(period=period, country=ctry, currency=curr, scope=sc, db_path=db_path)
            return {"tool": tool_name, "status": "OK", "agent": "Profitability & Genealogy Agent", "data": fc}
    except Exception as exc:
        return {"tool": tool_name, "status": "ERROR", "error": str(exc)}

    return {"tool": tool_name, "status": "UNHANDLED"}


def _route_specialist_tools(question: str, active_page: str) -> tuple[str, List[str]]:
    """Classify user query into an authorized specialist agent and ordered bounded tool plan."""
    q = question.lower()
    tools: List[str] = []
    specialist = "Executive Synthesis Orchestrator"

    if any(k in q for k in ("variance", "unexplained", "investigat", "gl", "4010000", "outlier", "anomaly", "ck13n", "process order", "markup vs cost", "underlying cost", "supplier cost")):
        specialist = "Manufacturing Variance Orchestrator"
        if any(k in q for k in ("investigat", "audit", "unexplained", "order")):
            tools.extend(["tool_mv_run_investigation", "tool_mv_attribution_breakdown", "tool_mv_anomaly_scan"])
        else:
            tools.extend(["tool_mv_attribution_breakdown", "tool_mv_product_impact", "tool_mv_anomaly_scan", "tool_variance_investigation"])
    if any(k in q for k in ("cogs", "phase 1", "phase 2", "phase transition", "when should phase", "stabiliz", "r13", "r14", "acc", "normalized cost", "turnover", "transition")):
        if any(k in q for k in ("phase", "when should", "stabiliz", "turnover", "delaying", "transition", "parallel", "demand decrease", "what-if", "what if")):
            specialist = "Phase Transition Agent"
            tools.extend(["tool_phase_transition_intelligence", "tool_cogs_workspace_status"])
        else:
            specialist = "COGS Normalization Specialist"
            tools.extend(["tool_cogs_workspace_status", "tool_cogs_normalization", "tool_cogs_product_deep_dive"])
    if any(k in q for k in ("inventory", "soh", "fifo", "weighted", "lifo", "git", "goods in transit", "reserve", "aging", "roll-forward", "roll forward", "mixed price", "mixed-price", "slow moving", "slow-moving", "future cogs", "double-counting", "double counting", "reconstruct", "lot", "batch", "supplier", "destination", "where will", "profit", "margin", "reserved", "allocated")):
        specialist = "Inventory & Cost-Layer Intelligence Agent"
        tools.append("tool_inv_workspace_status")
        if any(k in q for k in ("lot", "supplier", "destination", "where will", "reserved", "intercompany sales", "external sales", "allocated")):
            tools.append("tool_inv_lot_destinations")
        if any(k in q for k in ("order", "profit", "margin", "genealogy", "analytical", "percentage", "ord-", "sale-", "ic-")):
            tools.append("tool_inv_order_profitability")
        if any(k in q for k in ("git", "transit", "shipment", "ownership", "incoterm", "duplicate")):
            tools.append("tool_inv_git_investigation")
        if any(k in q for k in ("mixed", "layer", "fifo", "weighted", "reconstruct", "formula", "why does", "material")):
            tools.append("tool_inv_material_deep_dive")
        if any(k in q for k in ("aging", "slow", "future", "outlook", "deplete", "when will", "runoff", "lifecycle")):
            tools.append("tool_inv_exposure_outlook")
    if any(k in q for k in ("precedence", "markup", "rule", "policy", "clause", "d12", "d24", "ambig")):
        specialist = "Transfer Pricing Policy & Tax Specialist"
        tools.extend(["tool_master_precedence", "tool_dynamic_ic_changes", "tool_policy_rag_search"])
    if any(k in q for k in ("trace", "bom", "flow", "downstream", "upstream", "plant", "affect", "where does")) or bool(_MAT_CODE_RE.search(question)):
        if specialist == "Executive Synthesis Orchestrator":
            specialist = "Supply Chain NetworkX Flow Specialist"
        tools.append("tool_flow_trace")
    if any(k in q for k in ("country", "profit", "ebit", "indonesia", "netherlands", "thailand", "7.4", "fixed margin", "bearing", "duty", "duties", "net-to-zero", "net to zero")):
        specialist = "Country Profitability & Bearing Specialist"
        tools.append("tool_country_bridge")
    if any(k in q for k in ("forecast", "predict", "wape", "backtest", "horizon", "shock")):
        specialist = "Predictive Demand & Impact Specialist"
        tools.append("tool_forecast_scenario")
    if any(k in q for k in ("optimi", "route", "after-tax", "after tax", "capacity", "lane")):
        specialist = "Constrained Flow Optimization Specialist"
        tools.append("tool_route_optimizer")

    if not tools:
        # Page-aware default specialist fallback
        page_l = active_page.lower()
        if "variance" in page_l:
            specialist = "Manufacturing Variance Orchestrator"
            tools = ["tool_mv_attribution_breakdown", "tool_mv_product_impact", "tool_mv_anomaly_scan"]
        elif "cogs" in page_l or "norm" in page_l:
            specialist = "COGS Normalization Specialist"
            tools = ["tool_cogs_workspace_status", "tool_cogs_normalization", "tool_phase_transition_intelligence"]
        elif "inv" in page_l:
            specialist = "Inventory & Cost-Layer Intelligence Agent"
            tools = ["tool_inv_workspace_status", "tool_inv_material_deep_dive", "tool_inv_exposure_outlook"]
        elif "forecast" in page_l:
            tools = ["tool_forecast_scenario"]
        elif "opt" in page_l:
            tools = ["tool_route_optimizer"]
        else:
            tools = ["tool_country_bridge", "tool_policy_rag_search"]

    # Always include policy check when rules/methodology asked
    if "r27" in q or "policy" in q or "compliance" in q:
        if "tool_policy_rag_search" not in tools:
            tools.append("tool_policy_rag_search")
    # Deduplicate preserving order
    dedup = list(dict.fromkeys(tools))
    return specialist, dedup[:4]


def orchestrate_ai_intelligence(
    *,
    actor: ActorContext,
    question: str,
    period: str = "2025-12",
    active_page: str = "overview",
    active_country: Optional[str] = None,
    active_material: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Run bounded multi-turn multi-specialist tool orchestration + optional live Gemini function-calling synthesis."""
    # Resolve entity/material focus from current question or multi-turn conversation history
    extracted_mat = None
    m_curr = _MAT_CODE_RE.search(question or "")
    if m_curr:
        raw_m = m_curr.group(0).upper()
        extracted_mat = raw_m if raw_m.startswith("DEMO-") else f"DEMO-{raw_m}"
    elif history:
        for turn in reversed(history):
            m_hist = _MAT_CODE_RE.search(str(turn.get("content", "")))
            if m_hist:
                raw_m = m_hist.group(0).upper()
                extracted_mat = raw_m if raw_m.startswith("DEMO-") else f"DEMO-{raw_m}"
                break

    extracted_plant = None
    p_curr = _PLANT_CODE_RE.search(question or "")
    if p_curr:
        extracted_plant = p_curr.group(0).upper()

    effective_question = question
    if extracted_mat and history and not m_curr and any(w in question.lower() for w in ("it", "that", "countries", "plants", "affected", "downstream")):
        effective_question = f"{question} (context material {extracted_mat})"

    specialist, planned_tools = _route_specialist_tools(effective_question, active_page)
    resolved_mat = extracted_mat or active_material or "DEMO-RM-001"
    resolved_fg = resolved_mat if "FG" in resolved_mat else (active_material if active_material and "FG" in active_material else None)
    resolved_rm = resolved_mat if ("RM-" in resolved_mat or "SEMI-" in resolved_mat) and m_curr else None
    direction = "backward" if ("backward" in question.lower() or "upstream" in question.lower() or "DEMO-FG-" in resolved_mat) else "forward"
    ql = (question or "").lower()
    base_args: Dict[str, Any] = {
        "period": period,
        "country": active_country if active_country and active_country != "ALL" else None,
        "ipc": resolved_mat if m_curr else None,
        "material_id": resolved_mat,
        "order_id": (re.search(r"(?:DEMO-)?(?:ORD|SALE|IC)-\d{4,}", question or "", re.IGNORECASE).group(0).upper() if re.search(r"(?:DEMO-)?(?:ORD|SALE|IC)-\d{4,}", question or "", re.IGNORECASE) else None),
        "product_ipc": resolved_fg,
        "material_ipc": resolved_rm,
        "parent_ipc": resolved_mat if "FG" in resolved_mat or "SEMI" in resolved_mat else "DEMO-FG-001",
        "plant_id": extracted_plant,
        "direction": direction,
        "compare_parallel": any(w in ql for w in ("parallel", "phase 2 today", "would the phase 2", "different")),
        "demand_multiplier": 0.8 if "demand decrease" in ql or "demand drop" in ql else (1.2 if "demand increase" in ql else 1.0),
        "allocation_mode": "HISTORICAL_FIXED_MARGIN" if ("fixed margin" in ql or "7.4" in ql or "bearing" in ql) else "OFFICIAL",
        "query": effective_question,
    }

    tool_outputs: List[Dict[str, Any]] = []
    allowed_tool_names: List[str] = []
    for tname in planned_tools:
        res = execute_rbac_tool(tname, base_args, actor=actor, db_path=db_path)
        tool_outputs.append(res)
        if res["status"] == "OK":
            allowed_tool_names.append(tname)

    mode = "DETERMINISTIC_TOOL_ORCHESTRATED"
    llm_answer: Optional[str] = None

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key and any(t["status"] == "OK" for t in tool_outputs):
        try:
            from google import genai
            from google.genai import types

            model = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=15000, retry_options=types.HttpRetryOptions(attempts=1)),
            )
            func_decls = [
                types.FunctionDeclaration(
                    name=tn,
                    description=TOOL_SPECS[tn]["description"],
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={pk: types.Schema(type=types.Type.STRING) for pk in TOOL_SPECS[tn]["parameters"]},
                    ),
                )
                for tn in TOOL_SPECS
                if any(actor.has_permission(p) for p in TOOL_SPECS[tn]["required_permissions"])
            ]
            cfg = types.GenerateContentConfig(tools=[types.Tool(function_declarations=func_decls)]) if func_decls else None
            sys_context = (
                f"You are the {specialist} inside IFF UC02 Intercompany Transfer Pricing Intelligence.\n"
                f"Actor: {actor.role}, Allowed Countries: {list(actor.allowed_countries)}, Period: {period}.\n"
                f"Already verified deterministic tool outputs:\n{json.dumps([t for t in tool_outputs if t['status'] == 'OK'], default=str)[:4500]}\n"
                "Rules: ONLY cite numbers directly observed in verified tool outputs. Enforce R27 non-summation (never sum Manufacturing Variance + COGS + SOH Reserve). Use plain readable prose without markdown asterisks."
            )
            contents: List[Any] = [sys_context + f"\n\nUser Question: {question}"]
            resp = client.models.generate_content(model=model, contents=contents, config=cfg)

            # Bounded 2-round tool-calling loop if model requests an extra tool call
            for _round in range(2):
                fcalls = getattr(resp, "function_calls", None) or []
                if not fcalls:
                    break
                tool_parts = []
                for fc in fcalls[:3]:
                    t_res = execute_rbac_tool(fc.name, dict(fc.args or {}), actor=actor, db_path=db_path)
                    tool_outputs.append(t_res)
                    tool_parts.append(types.Part.from_function_response(name=fc.name, response={"result": t_res}))
                contents.append(resp.candidates[0].content)
                contents.append(types.Content(role="user", parts=tool_parts))
                resp = client.models.generate_content(model=model, contents=contents, config=cfg)

            if resp and getattr(resp, "text", None):
                llm_answer = resp.text.strip().replace("**", "")
                mode = "GEMINI_TOOL_CALLING"
        except Exception:
            pass

    ok_count = sum(1 for t in tool_outputs if t["status"] == "OK")
    confidence_score = round(min(0.99, 0.45 + 0.45 * (ok_count / max(len(tool_outputs), 1))), 2) if ok_count > 0 else 0.25
    return {
        "specialist_routed": specialist,
        "mode": mode,
        "resolved_material_id": resolved_mat,
        "confidence_score": confidence_score,
        "r36_review_required": confidence_score < 0.70,
        "tools_executed": [
            {"tool": t["tool"], "status": t["status"]} for t in tool_outputs
        ],
        "tool_results": tool_outputs,
        "llm_answer": llm_answer,
    }
