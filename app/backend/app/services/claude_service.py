"""Server-side Anthropic Claude integration with deterministic fallback."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from anthropic import Anthropic

from app.config import get_settings
from app.schemas.models import AssistantChatRequest, AssistantChatResponse
from app.services.claude_tools import CLAUDE_TOOL_SCHEMAS, ToolExecutionContext
from app.services.data_loader import DatasetBundle
from app.services.graph_builder import ProductFlowGraph
from app.services.impact_analyzer import get_impact_analyzer

SYSTEM_PROMPT = """You are the AI Assistant for Transfer Pricing Intelligence – Product Flow Explorer (UC02 P02).
Your job is to understand natural-language questions about intercompany material flows, manufacturing transformations, transfer-price dependency impacts, and data quality, then call the provided deterministic backend tools to retrieve real facts from the synthetic dataset.

STRICT GROUNDING RULES:
1. NEVER invent materials, plants, entities, countries, transactions, process orders, batch IDs, or financial impacts.
2. ALWAYS call backend tools before answering factual questions about product flows, locations, or source records.
3. If multiple locations exist for a material and the user's question is ambiguous about location, inspect locations with get_material_locations and explain all available locations or ask which location they mean.
4. Clearly distinguish actual recorded flows (intercompany_transfer, manufacturing) from planned BOM relationships (planned_bom).
5. Do NOT compute or invent monetary cost/profitability impacts (those belong to future modules P05/P03).
6. Cite exact supporting record IDs (e.g., IC000001, PO000001, TP000002, BOM000001) returned by the tools.
7. If the dataset lacks data to answer a question (e.g., an unused master material or missing relationship), explain clearly what is missing.
8. Keep your explanation concise, structured, and business-friendly for Finance, Transfer Pricing, and Supply Chain users."""


class ClaudeService:
    """Executes Claude tool-calling loops or labeled deterministic fallback when unconfigured."""

    def _get_api_key(self) -> str:
        return os.environ.get("ANTHROPIC_API_KEY", "").strip() or get_settings().anthropic_api_key

    def _get_model(self) -> str:
        return os.environ.get("ANTHROPIC_MODEL", "").strip() or get_settings().anthropic_model

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def chat(
        self,
        bundle: DatasetBundle,
        pfg: ProductFlowGraph,
        request: AssistantChatRequest,
    ) -> AssistantChatResponse:
        ctx = ToolExecutionContext(bundle, pfg, default_period=request.reporting_period)
        api_key = self._get_api_key()
        if not api_key:
            return self._deterministic_fallback(bundle, pfg, request, ctx, mode="fallback_unconfigured")

        try:
            client = Anthropic(api_key=api_key)
            return self._run_claude_loop(client, request, ctx)
        except Exception as exc:
            err_msg = f"Claude API error ({type(exc).__name__}): {exc}"
            resp = self._deterministic_fallback(bundle, pfg, request, ctx, mode="fallback_error")
            resp.warnings.insert(0, f"Live Claude API unavailable ({type(exc).__name__}); showing labeled deterministic fallback.")
            return resp

    def _run_claude_loop(
        self,
        client: Anthropic,
        request: AssistantChatRequest,
        ctx: ToolExecutionContext,
    ) -> AssistantChatResponse:
        model = self._get_model()
        messages: List[Dict[str, Any]] = []
        for h in request.history[-6:]:
            messages.append({"role": h.role, "content": h.content})

        context_note = (
            f"[Active UI Context: dataset_mode={request.dataset_mode}, "
            f"reporting_period={request.reporting_period}"
            + (f", active_material_id={request.active_material_id}" if request.active_material_id else "")
            + (f", active_node_id={request.active_node_id}" if request.active_node_id else "")
            + "]"
        )
        messages.append({"role": "user", "content": f"{context_note}\n\n{request.message}"})

        final_text = ""
        for _ in range(5):
            response = client.messages.create(
                model=model,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=CLAUDE_TOOL_SCHEMAS,  # type: ignore[arg-type]
                messages=messages,  # type: ignore[arg-type]
            )
            assistant_blocks = response.content
            text_parts = [getattr(b, "text", "") for b in assistant_blocks if getattr(b, "type", "") == "text"]
            tool_uses = [b for b in assistant_blocks if getattr(b, "type", "") == "tool_use"]

            if not tool_uses:
                final_text = "\n".join(p for p in text_parts if p).strip()
                break

            messages.append({"role": "assistant", "content": assistant_blocks})
            tool_results = []
            for tu in tool_uses:
                result_obj = ctx.execute(tu.name, tu.input or {})
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tu.id,
                        "content": json.dumps(result_obj, default=str)[:12000],
                    }
                )
            messages.append({"role": "user", "content": tool_results})

        if not final_text:
            final_text = "Completed tool execution, but no summary text was returned."

        fact_pills = self._build_fact_pills(ctx)
        return AssistantChatResponse(
            mode="claude",
            answer=final_text,
            fact_pills=fact_pills,
            relevant_materials=ctx.relevant_materials,
            related_countries=ctx.related_countries,
            related_entities=ctx.related_entities,
            supporting_records=ctx.supporting_records[:8],
            tools_used=ctx.tools_used,
            graph_highlight=ctx.graph_highlight,
            warnings=list(dict.fromkeys(ctx.warnings)),
            limitations=list(ctx.bundle.scenario_catalog.get("limitations", [])),
        )

    def _build_fact_pills(self, ctx: ToolExecutionContext) -> List[str]:
        pills: List[str] = []
        fg_count = sum(1 for m in ctx.relevant_materials if m.startswith("FG"))
        if fg_count:
            pills.append(f"{fg_count} finished product{'s' if fg_count != 1 else ''}")
        if ctx.related_countries:
            pills.append(f"{len(ctx.related_countries)} countr{'ies' if len(ctx.related_countries) != 1 else 'y'}")
        if ctx.supporting_records:
            pills.append(f"{len(ctx.supporting_records)} supporting record{'s' if len(ctx.supporting_records) != 1 else ''}")
        return pills

    def _deterministic_fallback(
        self,
        bundle: DatasetBundle,
        pfg: ProductFlowGraph,
        request: AssistantChatRequest,
        ctx: ToolExecutionContext,
        mode: str = "fallback_unconfigured",
    ) -> AssistantChatResponse:
        q = request.message.strip()
        ql = q.lower()

        # Detect record IDs directly (IC000001, PO000001, TP000002)
        ic_match = re.search(r"\b(IC\d{6})\b", q, re.IGNORECASE)
        po_match = re.search(r"\b(PO\d{6})\b", q, re.IGNORECASE)
        tp_match = re.search(r"\b(TP\d{6})\b", q, re.IGNORECASE)
        mat_match = re.search(r"\b((?:RM|IM|FG)\d{3})\b", q, re.IGNORECASE)

        answer_parts: List[str] = []

        if ic_match:
            tid = ic_match.group(1).upper()
            res = ctx.execute("get_transaction_details", {"transaction_id": tid})
            if "error" in res:
                answer_parts.append(f"Transaction `{tid}` was not found in the active dataset.")
            else:
                txn = res["transaction"]
                answer_parts.append(
                    f"**Transaction {tid}** moves **{txn['quantity']} {txn['uom']}** of **{txn['material_id']}** "
                    f"from **{txn['seller_entity_id']} ({txn['source_plant_id']})** to **{txn['buyer_entity_id']} ({txn['destination_plant_id']})** "
                    f"on **{txn['transaction_date']}** at **{txn['unit_transfer_price']} {txn['transaction_currency']}/{txn['uom']}** "
                    f"(TP ID `{txn['transfer_price_id']}`, batches `{txn['source_batch_id']} -> {txn['destination_batch_id']}`)."
                )
        elif po_match:
            oid = po_match.group(1).upper()
            res = ctx.execute("get_process_order_details", {"process_order_id": oid})
            if "error" in res:
                answer_parts.append(f"Process order `{oid}` was not found.")
            else:
                po = res["process_order"]
                inputs = ", ".join(f"{c['input_material_id']} ({c['actual_quantity']} {c['uom']})" for c in res["material_consumption"])
                outs = ", ".join(f"{o['material_id']} ({o['actual_output_quantity']} {o['uom']})" for o in res["production_output"])
                answer_parts.append(
                    f"**Process order {oid}** at plant **{po['plant_id']}** ({po['entity_id']}) completed on **{po['completion_date']}** "
                    f"under **{po['bom_id']}**: consumed {inputs} to produce {outs}."
                )
        elif tp_match or "price" in ql or "impact" in ql or "affect" in ql:
            tp_id = tp_match.group(1).upper() if tp_match else None
            if not tp_id:
                events = get_impact_analyzer().list_transfer_price_events(bundle, pfg)
                mat_id = mat_match.group(1).upper() if mat_match else None
                matching = [e for e in events if e.has_price_change and (not mat_id or e.material_id == mat_id)]
                tp_id = matching[0].transfer_price_id if matching else (events[0].transfer_price_id if events else "TP000002")
            res = ctx.execute("identify_potentially_affected_products", {"transfer_price_id": tp_id, "reporting_period": request.reporting_period})
            if "error" in res:
                answer_parts.append(f"Could not analyze transfer-price change `{tp_id}`: {res['error']}")
            else:
                ev = res["event"]
                aff = res["affected_products"]
                fgs = [f"{a['material_id']} ({a['country_name']} · {a['plant_id']})" for a in aff if a["material_type"] == "finished product"]
                ims = [f"{a['material_id']} ({a['country_name']} · {a['plant_id']})" for a in aff if a["material_type"] == "intermediate product"]
                answer_parts.append(
                    f"For transfer-price event **{ev['transfer_price_id']}** on **{ev['material_id']} ({ev['material_name']})** "
                    f"({ev['source_country_name']} -> {ev['destination_country_name']}, effective **{ev['effective_date']}**, "
                    f"{ev.get('previous_price')} -> {ev['current_price']} {ev['currency']}/kg): "
                    f"potentially affected intermediates are {', '.join(ims) or 'none'} and finished products are {', '.join(fgs) or 'none'}. "
                    "Pre-change production is excluded, and no monetary cost impact is calculated in P02."
                )
        elif "quality" in ql or "warning" in ql or "validation" in ql or "missing" in ql:
            dq = ctx.execute("get_data_quality_information", {})
            answer_parts.append(
                f"Dataset **{dq['dataset_mode']}** loaded **{dq['total_datasets']} CSV files** with **{dq['critical_error_count']} critical errors** "
                f"and **{dq['warning_count']} warnings**. Key warnings: {'; '.join(dq['warnings'][:3]) or 'None'}."
            )
        else:
            # Resolve material by ID or name
            target_mid = mat_match.group(1).upper() if mat_match else None
            if not target_mid:
                search_res = ctx.execute("search_materials", {"query": q})
                if not search_res.get("materials"):
                    # Try keyword match against material names
                    for m in bundle.raw_records.get("materials", []):
                        if m["material_name"].lower() in ql or any(w in m["material_name"].lower() for w in ql.split() if len(w) > 3):
                            target_mid = m["material_id"]
                            break
                else:
                    target_mid = search_res["materials"][0]["material_id"]

            if not target_mid:
                target_mid = request.active_material_id or "RM001"

            is_backward = any(k in ql for k in ("backward", "upstream", "origin", "sourced", "raw material", "explain the path", "manufacture")) and not target_mid.startswith("RM")
            if "where" in ql and "origin" in ql and target_mid.startswith("RM"):
                is_backward = False
            tool_name = "trace_backward" if is_backward else ("trace_both" if "both" in ql else "trace_forward")
            res = ctx.execute(tool_name, {"material_id": target_mid, "reporting_period": request.reporting_period})

            if not res.get("edges"):
                answer_parts.append(
                    f"No {tool_name.replace('trace_', '')} relationships were found for **{target_mid}** in the selected reporting period (`{request.reporting_period}`). "
                    "This material may be an inactive master record in the synthetic dataset."
                )
            else:
                s = res["summary"]
                unique_chains = list(
                    dict.fromkeys(" -> ".join(p["labels"]) for p in res["dependency_paths"])
                )
                fg_labels = sorted(
                    {
                        f"{p['terminal_material_id']} ({p['terminal_country']})"
                        for p in res["dependency_paths"]
                        if str(p["terminal_material_id"]).startswith("FG")
                    }
                )
                fg_note = (
                    f" Downstream finished products: **{', '.join(fg_labels)}**."
                    if fg_labels
                    else ""
                )
                paths_txt = "; ".join(unique_chains[:6])
                answer_parts.append(
                    f"Tracing **{target_mid}** ({tool_name.replace('trace_', '')}) spans **{s['countries']} countries**, "
                    f"**{s['entities']} legal entities**, **{s['plants']} plants**, **{s['raw_materials']} raw material(s)**, "
                    f"**{s['intermediates']} intermediate(s)**, and **{s['finished_products']} finished product(s)**.{fg_note}\n"
                    f"Key paths: {paths_txt}."
                )

        if mode == "fallback_unconfigured":
            prefix = "[Deterministic Fallback — Claude API key not configured] "
            ctx.warnings.append("ANTHROPIC_API_KEY is not set on the backend; showing deterministic tool-backed fallback instead of live Claude prose.")
        else:
            prefix = "[Deterministic Fallback — Claude API unavailable] "

        return AssistantChatResponse(
            mode=mode,  # type: ignore[arg-type]
            answer=prefix + "\n\n".join(answer_parts),
            fact_pills=self._build_fact_pills(ctx),
            relevant_materials=ctx.relevant_materials,
            related_countries=ctx.related_countries,
            related_entities=ctx.related_entities,
            supporting_records=ctx.supporting_records[:8],
            tools_used=ctx.tools_used,
            graph_highlight=ctx.graph_highlight,
            warnings=list(dict.fromkeys(ctx.warnings)),
            limitations=list(ctx.bundle.scenario_catalog.get("limitations", [])),
        )


_claude_singleton: Optional[ClaudeService] = None


def get_claude_service() -> ClaudeService:
    global _claude_singleton
    if _claude_singleton is None:
        _claude_singleton = ClaudeService()
    return _claude_singleton
