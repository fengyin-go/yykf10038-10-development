"""撤疑送检交接联 API 路由。

前缀 /api/handover。核心约束：同一盒样本在任一时刻只有一个负责交接方；
承运中、实验室已接管、已退回必须可区分；重复提交回执不新增交接。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.schemas import ActionResult
from app.services import handover
from app.services.handover import (
    STATUS_CARRIER,
    STATUS_LAB,
    STATUS_PENDING,
    STATUS_RETURNED,
    current_holder,
    ensure_slip,
    handover_detail,
    handover_events,
    handover_list,
    issue_return_instruction,
    lab_custody,
    return_to_station,
    sample_handover_summary,
    submit_receipt,
)

router = APIRouter(prefix="/api/handover", tags=["撤疑送检交接"])

HANDOVER_STATUSES = [STATUS_PENDING, STATUS_CARRIER, STATUS_LAB, STATUS_RETURNED]


def _result_message(ok: bool, message: str, slip: dict | None) -> ActionResult:
    return ActionResult(ok=ok, message=message, entry=slip)


@router.get("")
def list_handovers(
    status: str | None = Query(default=None),
    box_no: str | None = Query(default=None),
    observation_id: int | None = Query(default=None),
    sample_id: int | None = Query(default=None),
    with_events: bool = Query(default=False),
) -> dict:
    """交接联列表：按样本盒号、观测或交接状态筛选。"""
    items = handover_list(
        status=status,
        box_no=box_no,
        observation_id=observation_id,
        sample_id=sample_id,
        with_events=with_events,
    )
    return {"ok": True, "statuses": HANDOVER_STATUSES, "items": items, "total": len(items)}


@router.get("/observation/{observation_id}/review-evidence")
def get_review_evidence(observation_id: int) -> dict:
    """观测复核查验：可用证据、暂停引用的检测记录与阻断原因。"""
    evidence = handover.review_evidence(observation_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail=f"观测记录 {observation_id} 不存在")
    return {"ok": True, "observation_id": observation_id, **evidence}


@router.get("/observation/{observation_id}")
def get_observation_handovers(observation_id: int) -> dict:
    """按观测查关联样本的交接联与当前持盒方。"""
    items = handover_list(observation_id=observation_id, with_events=True)
    return {"ok": True, "observation_id": observation_id, "items": items, "total": len(items)}


@router.get("/sample/{sample_id}")
def get_sample_handover(sample_id: int) -> dict:
    """回到送检记录核对：实际持盒人、下一程提盒凭据与到站封条。"""
    summary = sample_handover_summary(sample_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"样本 {sample_id} 不存在")
    return {"ok": True, "sample_id": sample_id, **summary}


@router.get("/box/{box_no}/holder")
def get_box_holder(box_no: str) -> dict:
    """核对某盒样本当前唯一持盒方。"""
    holder = current_holder(box_no)
    if holder is None:
        raise HTTPException(status_code=404, detail=f"样本盒 {box_no} 尚无交接联")
    return {"ok": True, **holder}


@router.get("/{slip_id}/events")
def get_handover_events(slip_id: int) -> dict:
    """回查交接联全部签收事件（含历史签收）。"""
    if handover_detail(slip_id) is None:
        raise HTTPException(status_code=404, detail=f"交接联 {slip_id} 不存在")
    events = handover_events(slip_id=slip_id)
    return {"ok": True, "slip_id": slip_id, "events": events, "total": len(events)}


@router.get("/{slip_id}")
def get_handover(slip_id: int) -> dict:
    if handover_detail(slip_id) is None:
        raise HTTPException(status_code=404, detail=f"交接联 {slip_id} 不存在")
    return {"ok": True, "handover": handover_detail(slip_id)}


@router.post("/open")
def open_handover(
    observation_id: int | None = Query(default=None),
    sample_id: int | None = Query(default=None),
    box_no: str | None = Query(default=None),
    actor: str = Query(default="保护站"),
) -> ActionResult:
    """从样本送检记录或观测办理撤疑送检交接；同一盒重复打开沿用原交接联。"""
    slip, message, _created = ensure_slip(
        observation_id=observation_id, sample_id=sample_id, box_no=box_no, actor=actor
    )
    return _result_message(slip is not None, message, slip)


@router.post("/{slip_id}/return-instruction")
def create_return_instruction(
    slip_id: int,
    credential_no: str | None = Query(default=None),
    actor: str = Query(default="保护站"),
) -> ActionResult:
    """发出退回指示，登记返程司机的提盒凭据；不改变实际持盒方。"""
    slip, message, _created = issue_return_instruction(
        slip_id=slip_id, credential_no=credential_no, actor=actor
    )
    return _result_message(slip is not None, message, slip)


@router.post("/{slip_id}/receipt")
def create_receipt(
    slip_id: int,
    receipt_no: str | None = Query(default=None),
    actor: str = Query(default="实验室保管员"),
) -> ActionResult:
    """实验室提交接收回执；同一盒重复提交不新增交接。"""
    slip, message, _created = submit_receipt(
        slip_id=slip_id, receipt_no=receipt_no, actor=actor
    )
    return _result_message(slip is not None, message, slip)


@router.post("/{slip_id}/lab-custody")
def take_lab_custody(slip_id: int, actor: str = Query(default="实验室保管员")) -> ActionResult:
    """实验室凭接收回执与采集站授权落签代存，成为唯一持盒方。"""
    slip, message, _created = lab_custody(slip_id=slip_id, actor=actor)
    return _result_message(slip is not None, message, slip)


@router.post("/{slip_id}/station-return")
def sign_station_return(
    slip_id: int,
    seal_no: str | None = Query(default=None),
    seal_result: str = Query(default="一致"),
    actor: str = Query(default="采集站保管员"),
) -> ActionResult:
    """实物退回采集站并核对到站封条。"""
    slip, message, _created = return_to_station(
        slip_id=slip_id, seal_no=seal_no, seal_result=seal_result, actor=actor
    )
    return _result_message(slip is not None, message, slip)


@router.post("/{slip_id}/review-confirm")
def review_confirm(
    slip_id: int,
    observation_id: int | None = Query(default=None),
    adopted_test_record_ids: str | None = Query(default=None),
    remark: str = Query(default=""),
    actor: str = Query(default="保护站"),
) -> ActionResult:
    """由交接联办理观测复核确认；拒绝采纳暂停引用的检测记录。"""
    detail = handover_detail(slip_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"交接联 {slip_id} 不存在")
    target = observation_id or detail.get("关联观测ID")
    if not target:
        return ActionResult(ok=False, message="交接联未关联观测记录，无法办理复核确认")
    adopted = [
        int(part.strip()) for part in (adopted_test_record_ids or "").split(",")
        if part.strip().isdigit()
    ]
    entry, message = handover.confirm_review(
        int(target), adopted_test_record_ids=adopted, remark=remark, actor=actor
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)
