"""REST API routes serving SQLite-backed IFF_UC02_State2_Synthetic_Data."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.services.state2_service import get_state2_service

state2_router = APIRouter(prefix="/api/state2", tags=["State2-DB"])


class StartRunRequest(BaseModel):
    period: str = "2025-12"


class CommentRequest(BaseModel):
    period: str = "2025-12"
    author: str = "J. Chen"
    role: str = "Finance analyst"
    text: str = Field(..., min_length=1)


class ExceptionDecisionRequest(BaseModel):
    period: str = "2025-12"
    resolved: bool = True


class ReportDecisionRequest(BaseModel):
    period: str = "2025-12"
    approved: bool = True


class RevisionDecisionRequest(BaseModel):
    decision: str = "Approved"


@state2_router.get("/bootstrap")
def state2_bootstrap() -> Dict[str, Any]:
    return get_state2_service().get_bootstrap()


@state2_router.get("/close")
def state2_close(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
) -> Dict[str, Any]:
    return get_state2_service().get_close_data(period, country, entity, plant)


@state2_router.post("/close/run")
def state2_close_start_run(req: StartRunRequest) -> Dict[str, Any]:
    return get_state2_service().start_run(req.period)


@state2_router.post("/close/comment")
def state2_close_comment(req: CommentRequest) -> Dict[str, Any]:
    return get_state2_service().add_comment(req.period, req.author, req.role, req.text)


@state2_router.post("/close/exception")
def state2_close_exception(req: ExceptionDecisionRequest) -> Dict[str, Any]:
    return get_state2_service().set_exception_state(req.period, req.resolved)


@state2_router.post("/close/report")
def state2_close_report(req: ReportDecisionRequest) -> Dict[str, Any]:
    return get_state2_service().set_report_decision(req.period, req.approved)


@state2_router.get("/flow")
def state2_flow(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
    material: Optional[str] = Query(None),
    product_type: Optional[str] = Query(None),
    revision: Optional[str] = Query(None),
    direction: str = Query("Downstream"),
) -> Dict[str, Any]:
    return get_state2_service().get_flow_data(
        period, country, entity, plant, material, product_type, revision, direction
    )


@state2_router.get("/material/{ipc}")
def state2_material_detail(ipc: str) -> Dict[str, Any]:
    return get_state2_service().get_material_detail(ipc)


@state2_router.get("/pricing")
def state2_pricing(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
) -> Dict[str, Any]:
    return get_state2_service().get_pricing_data(period, country, entity, plant)


@state2_router.post("/pricing/revision/{markup_version_id}/decision")
def state2_pricing_decision(markup_version_id: str, req: RevisionDecisionRequest) -> Dict[str, Any]:
    return get_state2_service().decide_revision(markup_version_id, req.decision)


@state2_router.get("/finance")
def state2_finance(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
) -> Dict[str, Any]:
    return get_state2_service().get_finance_data(period, country, entity, plant)


@state2_router.get("/inventory")
def state2_inventory(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
) -> Dict[str, Any]:
    return get_state2_service().get_inventory_data(period, country, entity, plant)


@state2_router.get("/optimization")
def state2_optimization(period: str = Query("2025-12")) -> Dict[str, Any]:
    return get_state2_service().get_optimization_data(period)


@state2_router.get("/country")
def state2_country(
    period: str = Query("2025-12"),
    country: Optional[str] = Query(None),
    entity: Optional[str] = Query(None),
    plant: Optional[str] = Query(None),
) -> Dict[str, Any]:
    return get_state2_service().get_country_data(period, country, entity, plant)


@state2_router.get("/master")
def state2_master() -> Dict[str, Any]:
    return get_state2_service().get_master_data()
