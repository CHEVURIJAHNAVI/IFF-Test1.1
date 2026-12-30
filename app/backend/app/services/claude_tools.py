"""Deterministic backend tool definitions and executor for Claude tool calling."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from app.schemas.models import (
    AssistantGraphHighlight,
    ImpactAnalysisRequest,
    TraceRequest,
)
from app.services.data_loader import DatasetBundle
from app.services.data_validator import get_data_validator
from app.services.graph_builder import ProductFlowGraph
from app.services.impact_analyzer import get_impact_analyzer
from app.services.source_record_service import get_source_record_service
from app.services.tracing_engine import get_tracing_engine

CLAUDE_TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "name": "search_materials",
        "description": "Search synthetic materials by material ID or name and optional material type.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Material ID (e.g. RM001, FG001) or name substring (e.g. Citrus Oil)."},
                "material_type": {"type": "string", "description": "Optional: 'raw material', 'intermediate product', or 'finished product'."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_material_locations",
        "description": "Get all plants, entities, and countries where a material exists.",
        "input_schema": {
            "type": "object",
            "properties": {
                "material_id": {"type": "string", "description": "Material ID such as RM001, IM001, FG001."},
            },
            "required": ["material_id"],
        },
    },
    {
        "name": "trace_forward",
        "description": "Trace downstream product flows from a material-location (intercompany transfers, manufacturing stages, intermediates, and finished products).",
        "input_schema": {
            "type": "object",
            "properties": {
                "material_id": {"type": "string"},
                "node_id": {"type": "string", "description": "Optional exact node_id 'MAT::ENT::PLANT'."},
                "country_id": {"type": "string"},
                "plant_id": {"type": "string"},
                "reporting_period": {"type": "string", "description": "e.g. 'all', 'Q1 2026', '2026-04'."},
                "relationship_view": {"type": "string", "enum": ["combined", "actual", "planned"]},
                "max_depth": {"type": "integer", "default": 6},
            },
            "required": ["material_id"],
        },
    },
    {
        "name": "trace_backward",
        "description": "Trace upstream raw materials, intermediates, supplying entities, and plants contributing to a product.",
        "input_schema": {
            "type": "object",
            "properties": {
                "material_id": {"type": "string"},
                "node_id": {"type": "string"},
                "country_id": {"type": "string"},
                "plant_id": {"type": "string"},
                "reporting_period": {"type": "string"},
                "relationship_view": {"type": "string", "enum": ["combined", "actual", "planned"]},
                "max_depth": {"type": "integer", "default": 6},
            },
            "required": ["material_id"],
        },
    },
    {
        "name": "trace_both",
        "description": "Trace both upstream origins and downstream dependencies for a material-location.",
        "input_schema": {
            "type": "object",
            "properties": {
                "material_id": {"type": "string"},
                "node_id": {"type": "string"},
                "country_id": {"type": "string"},
                "plant_id": {"type": "string"},
                "reporting_period": {"type": "string"},
                "relationship_view": {"type": "string", "enum": ["combined", "actual", "planned"]},
                "max_depth": {"type": "integer", "default": 6},
            },
            "required": ["material_id"],
        },
    },
    {
        "name": "identify_potentially_affected_products",
        "description": "Identify downstream products, plants, entities, and countries potentially affected by a transfer-price change event.",
        "input_schema": {
            "type": "object",
            "properties": {
                "transfer_price_id": {"type": "string", "description": "Transfer price ID (e.g. TP000002) from transfer_price_history.csv."},
                "reporting_period": {"type": "string"},
                "relationship_view": {"type": "string", "enum": ["combined", "actual", "planned"]},
            },
            "required": ["transfer_price_id"],
        },
    },
    {
        "name": "get_transaction_details",
        "description": "Retrieve full source record details for an intercompany transaction ID (e.g. IC000001).",
        "input_schema": {
            "type": "object",
            "properties": {"transaction_id": {"type": "string"}},
            "required": ["transaction_id"],
        },
    },
    {
        "name": "get_process_order_details",
        "description": "Retrieve full manufacturing consumption and production output details for a process order ID (e.g. PO000001).",
        "input_schema": {
            "type": "object",
            "properties": {"process_order_id": {"type": "string"}},
            "required": ["process_order_id"],
        },
    },
    {
        "name": "get_node_details",
        "description": "Get details and supporting records for a specific graph node_id (MAT::ENT::PLANT).",
        "input_schema": {
            "type": "object",
            "properties": {"node_id": {"type": "string"}},
            "required": ["node_id"],
        },
    },
    {
        "name": "get_relationship_details",
        "description": "Get details and supporting records for a specific graph edge_id.",
        "input_schema": {
            "type": "object",
            "properties": {"edge_id": {"type": "string"}},
            "required": ["edge_id"],
        },
    },
    {
        "name": "get_data_quality_information",
        "description": "Get dataset validation checks, warnings, missing relationships, and limitations.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
]

GEMINI_TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": t["name"],
        "description": t["description"],
        "parameters": t["input_schema"],
    }
    for t in CLAUDE_TOOL_SCHEMAS
]


class ToolExecutionContext:
    """Tracks deterministic tool outputs to ground the final assistant response and graph highlight."""

    def __init__(self, bundle: DatasetBundle, pfg: ProductFlowGraph, default_period: str = "all"):
        self.bundle = bundle
        self.pfg = pfg
        self.default_period = default_period
        self.tools_used: List[str] = []
        self.relevant_materials: List[str] = []
        self.related_countries: List[str] = []
        self.related_entities: List[str] = []
        self.supporting_records: List[Dict[str, str]] = []
        self.warnings: List[str] = []
        self.graph_highlight: Optional[AssistantGraphHighlight] = None

    def _add_unique(self, target: List[str], item: Optional[str]) -> None:
        if item and item not in target:
            target.append(item)

    def execute(self, tool_name: str, tool_input: Dict[str, Any]) -> Dict[str, Any]:
        self.tools_used.append(tool_name)
        src_svc = get_source_record_service()
        tracer = get_tracing_engine()
        impact_svc = get_impact_analyzer()
        validator = get_data_validator()

        try:
            if tool_name == "search_materials":
                mats = src_svc.list_materials(
                    self.bundle,
                    self.pfg,
                    search=tool_input.get("query"),
                    material_type=tool_input.get("material_type"),
                )
                for m in mats[:10]:
                    self._add_unique(self.relevant_materials, m.material_id)
                return {
                    "count": len(mats),
                    "materials": [
                        {
                            "material_id": m.material_id,
                            "material_name": m.material_name,
                            "material_type": m.material_type,
                            "is_active_in_flows": m.is_active_in_flows,
                            "locations": [
                                f"{l.node_id} ({l.country_name}, {l.plant_id})"
                                for l in m.locations
                            ],
                        }
                        for m in mats[:15]
                    ],
                }

            if tool_name == "get_material_locations":
                mid = tool_input["material_id"]
                detail = src_svc.get_material_detail(self.bundle, self.pfg, mid)
                self._add_unique(self.relevant_materials, detail.material.material_id)
                for l in detail.locations:
                    self._add_unique(self.related_countries, l.country_name)
                    self._add_unique(self.related_entities, l.entity_name)
                return {
                    "material_id": detail.material.material_id,
                    "material_name": detail.material.material_name,
                    "material_type": detail.material.material_type,
                    "locations": [l.model_dump() for l in detail.locations],
                    "transfer_price_history": detail.transfer_price_history,
                }

            if tool_name in ("trace_forward", "trace_backward", "trace_both"):
                direction = {
                    "trace_forward": "forward",
                    "trace_backward": "backward",
                    "trace_both": "both",
                }[tool_name]
                req = TraceRequest(
                    material_id=tool_input["material_id"],
                    node_id=tool_input.get("node_id"),
                    country_id=tool_input.get("country_id"),
                    entity_id=tool_input.get("entity_id"),
                    plant_id=tool_input.get("plant_id"),
                    reporting_period=tool_input.get("reporting_period") or self.default_period,
                    relationship_view=tool_input.get("relationship_view") or "combined",
                    max_depth=tool_input.get("max_depth") or 6,
                    direction=direction,  # type: ignore[arg-type]
                )
                res = tracer.trace(self.pfg, req)
                for n in res.nodes:
                    self._add_unique(self.relevant_materials, n.material_id)
                    self._add_unique(self.related_countries, n.country_name)
                    self._add_unique(self.related_entities, n.entity_name)
                for row in res.supporting_records[:12]:
                    rec = {
                        "record_id": row.supporting_record_id,
                        "type": row.relationship_type,
                        "route": f"{row.from_material_id} ({row.from_location}) -> {row.to_material_id} ({row.to_location})",
                        "date": row.record_date or "",
                    }
                    if rec not in self.supporting_records:
                        self.supporting_records.append(rec)
                self.warnings.extend(res.warnings)
                if res.nodes:
                    self.graph_highlight = AssistantGraphHighlight(
                        material_id=req.material_id,
                        node_id=res.selected_node.node_id if res.selected_node else None,
                        direction=direction,  # type: ignore[arg-type]
                        reporting_period=req.reporting_period or "all",
                        relationship_view=req.relationship_view,
                        highlight_node_ids=[n.node_id for n in res.nodes],
                        highlight_edge_ids=[e.edge_id for e in res.edges],
                    )
                return {
                    "ambiguous": res.ambiguous,
                    "selected_node": res.selected_node.model_dump() if res.selected_node else None,
                    "candidate_nodes": [c.node_id for c in res.candidate_nodes],
                    "summary": res.summary.model_dump(),
                    "dependency_paths": [p.model_dump() for p in res.dependency_paths[:20]],
                    "edges": [
                        {
                            "edge_id": e.edge_id,
                            "relationship_type": e.relationship_type,
                            "from": f"{e.source_material_id} ({e.source_country_name} · {e.source_plant_id})",
                            "to": f"{e.target_material_id} ({e.target_country_name} · {e.target_plant_id})",
                            "record_count": e.record_count,
                            "sample_record_ids": e.supporting_record_ids[:5],
                            "date_range": f"{e.min_date}..{e.max_date}",
                        }
                        for e in res.edges
                    ],
                    "warnings": res.warnings,
                    "trace_completeness": res.trace_completeness,
                }

            if tool_name == "identify_potentially_affected_products":
                req = ImpactAnalysisRequest(
                    transfer_price_id=tool_input["transfer_price_id"],
                    reporting_period=tool_input.get("reporting_period") or self.default_period,
                    relationship_view=tool_input.get("relationship_view") or "combined",
                )
                res = impact_svc.analyze(self.bundle, self.pfg, req)
                for n in res.nodes:
                    self._add_unique(self.relevant_materials, n.material_id)
                    self._add_unique(self.related_countries, n.country_name)
                    self._add_unique(self.related_entities, n.entity_name)
                for row in res.supporting_records[:10]:
                    rec = {
                        "record_id": row.supporting_record_id,
                        "type": row.relationship_type,
                        "route": f"{row.from_material_id} ({row.from_location}) -> {row.to_material_id} ({row.to_location})",
                        "date": row.record_date or "",
                    }
                    if rec not in self.supporting_records:
                        self.supporting_records.append(rec)
                self.warnings.extend(res.warnings)
                self.graph_highlight = AssistantGraphHighlight(
                    material_id=res.event.material_id,
                    direction="forward",
                    reporting_period=req.reporting_period or "all",
                    relationship_view=req.relationship_view,
                    highlight_node_ids=[n.node_id for n in res.nodes],
                    highlight_edge_ids=[e.edge_id for e in res.edges],
                )
                return {
                    "event": res.event.model_dump(),
                    "summary": res.summary.model_dump(),
                    "exposure_summary": res.exposure_summary,
                    "affected_products": [p.model_dump() for p in res.affected_products],
                    "scope_note": res.scope_note,
                    "warnings": res.warnings,
                }

            if tool_name == "get_transaction_details":
                data = src_svc.get_transaction(self.bundle, self.pfg, tool_input["transaction_id"])
                txn = data["transaction"]
                self._add_unique(self.relevant_materials, txn["material_id"])
                rec = {
                    "record_id": txn["transaction_id"],
                    "type": "intercompany_transfer",
                    "route": f"{txn['material_id']} ({txn['source_plant_id']} -> {txn['destination_plant_id']})",
                    "date": txn["transaction_date"],
                }
                if rec not in self.supporting_records:
                    self.supporting_records.append(rec)
                return data

            if tool_name == "get_process_order_details":
                data = src_svc.get_process_order(self.bundle, self.pfg, tool_input["process_order_id"])
                po = data["process_order"]
                self._add_unique(self.relevant_materials, po["output_material_id"])
                rec = {
                    "record_id": po["process_order_id"],
                    "type": "manufacturing",
                    "route": f"BOM {po['bom_id']} -> {po['output_material_id']} ({po['plant_id']})",
                    "date": po["completion_date"],
                }
                if rec not in self.supporting_records:
                    self.supporting_records.append(rec)
                return data

            if tool_name == "get_node_details":
                return src_svc.get_node_details(self.pfg, tool_input["node_id"])

            if tool_name == "get_relationship_details":
                return src_svc.get_edge_details(self.pfg, tool_input["edge_id"])

            if tool_name == "get_data_quality_information":
                dq = validator.validate(self.bundle)
                return {
                    "dataset_mode": dq.dataset_mode,
                    "passed": dq.passed,
                    "total_datasets": dq.total_datasets,
                    "critical_error_count": dq.critical_error_count,
                    "warning_count": dq.warning_count,
                    "warnings": dq.warnings,
                    "missing_relationships": dq.missing_relationships,
                    "limitations": dq.limitations,
                }

            return {"error": f"Unknown tool: {tool_name}"}
        except Exception as exc:
            return {"error": str(exc)}
