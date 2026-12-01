"""撤疑送检交接领域服务。

一盒样本在任一时刻只允许一个负责交接方。交接联把「退回指示」和「接收回执」
两份在途凭据挂在同一盒样本上：凭据可以先于交割提交，但只有真正落签的一方
才会成为当前持盒方。重复提交同一盒的回执不会新增交接联。

交接状态：
- 承运中：运输员持盒（实物仍在路上，或已到实验室柜台但尚未落签）
- 实验室已接管：实验室保管员持盒（凭代存回执与采集站授权暂存）
- 已退回：采集站持盒（到站封条已核对）

所有状态变更和凭据登记都在本文件内完成；路由层只负责转交参数。
"""
from __future__ import annotations

import threading
from copy import deepcopy
from datetime import datetime
from typing import Any

from app.store import store

STATUS_PENDING = "待交接"
STATUS_CARRIER = "承运中"
STATUS_LAB = "实验室已接管"
STATUS_RETURNED = "已退回"

HOLDER_NONE = "未签收"
HOLDER_CARRIER = "运输员"
HOLDER_LAB = "实验室保管员"
HOLDER_STATION = "采集站"

_LOCK = threading.RLock()
_state: dict[str, Any] = {}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _blank(text: Any, default: str = "—") -> str:
    value = str(text or "").strip()
    return value or default


def _seed_state() -> dict[str, Any]:
    """预置东岭样本的现场状态：两份在途凭据都未落签，实物仍在运输员保冷箱。"""
    slip: dict[str, Any] = {
        "id": 1,
        "交接联编号": "HS-2026-001",
        "关联观测ID": 3,
        "关联观测": "林麝（东岭实验区）",
        "样本ID": 2,
        "样本编号": "SAMP-2026-002",
        "样本盒号": "BOX-2026-002",
        "交接场景": "实物仍在路上",
        "当前持盒方": HOLDER_CARRIER,
        "交接状态": STATUS_CARRIER,
        "退回指示编号": "RT-2026-002",
        "退回指示状态": "待取盒",
        "接收回执编号": "RC-2026-002",
        "接收回执状态": "待交割",
        "封条号": "SEAL-2026-002",
        "到站封条核对": "未核对",
        "到站核对时间": "",
        "代存授权": "—",
        "下一程提盒凭据": "RT-2026-002（返程司机待取盒）",
        "保冷时限": "返程8小时（可直达采集站）",
        "备注说明": "运输员已到实验室柜台，盒子仍在保冷箱；实验室已验盒号并开出待交割回执。",
        "pending": True,
        "abnormal": False,
    }
    slip["events"] = [
        {
            "event_id": 1,
            "时间": "2026-12-01 09:10:00",
            "类型": "创建交接联",
            "办理人": "保护站",
            "说明": "东岭观测标记存疑，要求将送检盒带回采集站核对原封条",
            "持盒方": HOLDER_CARRIER,
            "交接状态": STATUS_CARRIER,
            "凭据编号": "HS-2026-001",
        },
        {
            "event_id": 2,
            "时间": "2026-12-01 09:18:00",
            "类型": "发出退回指示",
            "办理人": "保护站",
            "说明": "返程司机凭退回指示在实验室柜台等待取盒",
            "持盒方": HOLDER_CARRIER,
            "交接状态": STATUS_CARRIER,
            "凭据编号": "RT-2026-002",
        },
        {
            "event_id": 3,
            "时间": "2026-12-01 09:22:00",
            "类型": "提交接收回执",
            "办理人": "实验室保管员",
            "说明": "实验室已验盒号并开出待交割回执，保管员等待落签，尚未签走实物",
            "持盒方": HOLDER_CARRIER,
            "交接状态": STATUS_CARRIER,
            "凭据编号": "RC-2026-002",
        },
    ]
    return {"slips": [slip], "next_id": 2, "next_event": 4}


def reset_handover_state() -> None:
    global _state
    with _LOCK:
        _state = _seed_state()


def _ensure_ready() -> None:
    if not _state:
        reset_handover_state()


reset_handover_state()


# ---------------------------------------------------------------------------
# 查询辅助
# ---------------------------------------------------------------------------

def _sample_for_box(box_no: str) -> dict[str, Any] | None:
    for sample in store.rows("sample"):
        if _sample_box(sample) == box_no:
            return sample
    return None


def _sample_box(sample: dict[str, Any]) -> str:
    return _blank(sample.get("样本盒号"), f"BOX-{_blank(sample.get('样本编号'), sample.get('id'))}")


def _find_slip(slip_id: int) -> dict[str, Any] | None:
    for slip in _state["slips"]:
        if int(slip.get("id", 0)) == int(slip_id):
            return slip
    return None


def get_slip(slip_id: int) -> dict[str, Any] | None:
    """对外暴露的交接联定位入口（尚未同步展示字段）。"""
    with _LOCK:
        _ensure_ready()
        return _find_slip(int(slip_id))



def _slip_for_box(box_no: str) -> dict[str, Any] | None:
    """同一盒样本只有一个未归档交接联。"""
    for slip in _state["slips"]:
        if _blank(slip.get("样本盒号")) == _blank(box_no) and slip.get("交接状态") != "已归档":
            return slip
    return None


def _resolve_slip(
    slip_id: int | None = None,
    box_no: str | None = None,
    sample_id: int | None = None,
) -> dict[str, Any] | None:
    if slip_id is not None:
        return _find_slip(int(slip_id))
    if box_no:
        return _slip_for_box(_blank(box_no, ""))
    if sample_id is not None:
        sample = store.find("sample", int(sample_id))
        if sample is not None:
            return _slip_for_box(_sample_box(sample))
    return None


def _samples_for_observation(observation_id: int) -> list[dict[str, Any]]:
    return [
        sample for sample in store.rows("sample")
        if int(sample.get("linked_observation_id") or 0) == int(observation_id)
    ]


def _append_event(
    slip: dict[str, Any],
    kind: str,
    actor: str,
    detail: str,
    credential_no: str = "",
) -> dict[str, Any]:
    event = {
        "event_id": _state["next_event"],
        "时间": _now(),
        "类型": kind,
        "办理人": actor,
        "说明": detail,
        "持盒方": slip.get("当前持盒方", HOLDER_NONE),
        "交接状态": slip.get("交接状态", STATUS_PENDING),
        "凭据编号": credential_no,
    }
    _state["next_event"] += 1
    slip.setdefault("events", []).append(event)
    return event


def _next_credential(prefix: str, slip: dict[str, Any]) -> str:
    year = datetime.now().strftime("%Y")
    return f"{prefix}-{year}-{int(slip['id']):03d}"


def _scene_of(slip: dict[str, Any]) -> str:
    status = slip.get("交接状态")
    if status == STATUS_LAB:
        return "检测方已接管"
    if status == STATUS_RETURNED:
        return "已退回采集站"
    return "实物仍在路上"


def _next_pickup_text(slip: dict[str, Any]) -> str:
    status = slip.get("交接状态")
    if status == STATUS_RETURNED:
        return (
            f"到站核对记录（封条 {_blank(slip.get('封条号'))}："
            f"{_blank(slip.get('到站封条核对'), '未核对')}）"
        )
    if status == STATUS_LAB:
        return (
            f"{_blank(slip.get('接收回执编号'))}（代存回执已落签）"
            f"，下一趟专车凭专车提盒单带回"
        )
    if slip.get("退回指示编号"):
        return f"{slip['退回指示编号']}（返程司机待取盒）"
    return "尚未发出提盒凭据"


def _sync_slip(slip: dict[str, Any]) -> None:
    slip["交接场景"] = _scene_of(slip)
    slip["下一程提盒凭据"] = _next_pickup_text(slip)
    slip["pending"] = slip.get("交接状态") not in (STATUS_RETURNED,)
    slip["abnormal"] = bool(slip.get("abnormal"))


def _view(slip: dict[str, Any], *, with_events: bool = True) -> dict[str, Any]:
    _sync_slip(slip)
    view = deepcopy(slip)
    if not with_events:
        view.pop("events", None)
    view["负责交接方"] = slip.get("当前持盒方")
    view["唯一持盒方"] = True
    return view


def _view_many(slips: list[dict[str, Any]], *, with_events: bool = False) -> list[dict[str, Any]]:
    return [_view(slip, with_events=with_events) for slip in slips]


def _sync_sample(sample: dict[str, Any] | None, slip: dict[str, Any]) -> None:
    """把交接状态同步回送检记录，并保证检测引用在撤疑期间保持暂停。"""
    if sample is None:
        return
    sample["样本盒号"] = _blank(slip.get("样本盒号"))
    sample["当前持盒方"] = _blank(slip.get("当前持盒方"))
    sample["封条号"] = _blank(slip.get("封条号"))
    sample["到站封条核对"] = _blank(slip.get("到站封条核对"), "未核对")
    status = slip.get("交接状态")
    if status == STATUS_LAB:
        sample["status"] = "实验室代存"
        sample["保管单位"] = HOLDER_LAB
    elif status == STATUS_RETURNED:
        sample["status"] = "已退回"
        sample["保管单位"] = HOLDER_STATION
    if sample.get("citation_suspended") or sample.get("检测引用") == "暂停引用":
        sample["citation_suspended"] = True
        sample["检测引用"] = "暂停引用"


# ---------------------------------------------------------------------------
# 并发保护：标记存疑、接收回执和退回请求可能同时提交
# ---------------------------------------------------------------------------

def suspend_citations(observation_id: int, reason: str = "") -> list[dict[str, Any]]:
    """观测标记存疑时暂停其关联检测记录的引用；可被在途凭据请求并发调用。"""
    with _LOCK:
        _ensure_ready()
        samples = _samples_for_observation(observation_id)
        for sample in samples:
            sample["citation_suspended"] = True
            sample["检测引用"] = "暂停引用"
            sample["引用暂停原因"] = reason or f"观测 {observation_id} 标记存疑"
            slip = _slip_for_box(_sample_box(sample))
            if slip is not None:
                _append_event(
                    slip, "暂停检测引用", "保护站",
                    reason or f"观测 {observation_id} 标记存疑，关联检测记录暂停引用",
                )
        return deepcopy(samples)


# ---------------------------------------------------------------------------
# 创建与凭据登记
# ---------------------------------------------------------------------------

def ensure_slip(
    *,
    observation_id: int | None = None,
    sample_id: int | None = None,
    box_no: str | None = None,
    actor: str = "保护站",
) -> tuple[dict[str, Any] | None, str, bool]:
    """取得（或创建）一盒样本的撤疑送检交接联；重复调用返回同一张。"""
    with _LOCK:
        _ensure_ready()
        sample: dict[str, Any] | None = None
        if sample_id is not None:
            sample = store.find("sample", int(sample_id))
        resolved_box = _blank(box_no, "")
        if sample is None and resolved_box:
            sample = _sample_for_box(resolved_box)
        if sample is None and observation_id is not None:
            linked = _samples_for_observation(int(observation_id))
            if linked:
                sample = linked[0]
        if sample is not None:
            resolved_box = _sample_box(sample)
            if sample_id is None:
                sample_id = int(sample.get("id", 0)) or None
            if observation_id is None:
                observation_id = int(sample.get("linked_observation_id") or 0) or None
        if not resolved_box:
            return None, "缺少样本盒号，无法建立撤疑送检交接联", False

        existing = _slip_for_box(resolved_box)
        if existing is not None:
            _sync_slip(existing)
            return existing, f"样本盒 {resolved_box} 已有交接联 {existing['交接联编号']}，沿用原交接", False

        obs = store.find("observation", int(observation_id)) if observation_id else None
        obs_label = "—"
        if obs is not None:
            obs_label = f"{_blank(obs.get('观测物种'))}（{_blank(obs.get('发现位置'))}）"

        status = STATUS_PENDING
        holder = HOLDER_NONE
        if sample is not None:
            if (
                sample.get("status") == "实验室代存"
                or sample.get("保管单位") == HOLDER_LAB
                or sample.get("当前持盒方") == HOLDER_LAB
            ):
                status, holder = STATUS_LAB, HOLDER_LAB
            elif sample.get("status") in ("已送检", "退回中", "结果已出"):
                status, holder = STATUS_CARRIER, HOLDER_CARRIER

        slip: dict[str, Any] = {
            "id": _state["next_id"],
            "交接联编号": f"HS-{datetime.now().strftime('%Y')}-{_state['next_id']:03d}",
            "关联观测ID": int(observation_id or 0) or None,
            "关联观测": obs_label,
            "样本ID": int(sample.get("id", 0)) if sample else (int(sample_id) if sample_id else None),
            "样本编号": _blank(sample.get("样本编号")) if sample else "—",
            "样本盒号": resolved_box,
            "交接场景": "检测方已接管" if status == STATUS_LAB else "实物仍在路上",
            "当前持盒方": holder,
            "交接状态": status,
            "退回指示编号": "",
            "退回指示状态": "未发出",
            "接收回执编号": "",
            "接收回执状态": "未提交",
            "封条号": _blank((sample or {}).get("封条号"), f"SEAL-{resolved_box}"),
            "到站封条核对": "未核对",
            "到站核对时间": "",
            "代存授权": "—",
            "下一程提盒凭据": "尚未发出提盒凭据",
            "保冷时限": "—",
            "备注说明": "由样本送检记录发起撤疑送检交接",
            "pending": True,
            "abnormal": False,
            "events": [],
        }
        _state["next_id"] += 1
        _state["slips"].append(slip)
        _append_event(
            slip, "创建交接联", actor,
            "由样本送检记录办理撤疑送检交接",
            slip["交接联编号"],
        )
        if obs is not None and obs.get("status") == "存疑":
            suspend_citations(int(observation_id), "观测标记存疑，检测引用暂停")
        _sync_sample(sample, slip)
        _sync_slip(slip)
        return slip, f"已建立撤疑送检交接联 {slip['交接联编号']}，当前持盒方：{holder}", True


def issue_return_instruction(
    *,
    slip_id: int | None = None,
    box_no: str | None = None,
    sample_id: int | None = None,
    observation_id: int | None = None,
    credential_no: str | None = None,
    actor: str = "保护站",
) -> tuple[dict[str, Any] | None, str, bool]:
    """发出退回指示。凭据只登记，不改变实际持盒方。"""
    with _LOCK:
        _ensure_ready()
        slip = _resolve_slip(slip_id, box_no, sample_id)
        created = False
        if slip is None:
            slip, message, created = ensure_slip(
                observation_id=observation_id,
                sample_id=sample_id,
                box_no=box_no,
                actor=actor,
            )
            if slip is None:
                return None, message, False
        if slip.get("交接状态") == STATUS_RETURNED:
            return slip, f"样本盒 {slip['样本盒号']} 已退回采集站，无需重复发出退回指示", False
        if slip.get("退回指示编号"):
            return (
                slip,
                f"退回指示 {slip['退回指示编号']} 已在途，重复提交不新增交接；"
                f"当前持盒方仍为 {slip.get('当前持盒方')}",
                False,
            )
        slip["退回指示编号"] = _blank(credential_no, _next_credential("RT", slip))
        slip["退回指示状态"] = "待取盒"
        if slip.get("交接状态") == STATUS_PENDING:
            slip["交接状态"] = STATUS_CARRIER
            slip["当前持盒方"] = HOLDER_CARRIER
        sample = store.find("sample", int(slip.get("样本ID") or 0)) if slip.get("样本ID") else None
        _append_event(
            slip, "发出退回指示", actor,
            "返程司机凭退回指示等待取盒，实物尚未签走",
            slip["退回指示编号"],
        )
        _sync_sample(sample, slip)
        _sync_slip(slip)
        return slip, f"退回指示 {slip['退回指示编号']} 已登记，当前持盒方仍为 {slip.get('当前持盒方')}", created


def submit_receipt(
    *,
    slip_id: int | None = None,
    box_no: str | None = None,
    sample_id: int | None = None,
    observation_id: int | None = None,
    receipt_no: str | None = None,
    actor: str = "实验室保管员",
) -> tuple[dict[str, Any] | None, str, bool]:
    """提交接收回执。同一盒只挂一份回执，重复提交不新增交接。"""
    with _LOCK:
        _ensure_ready()
        slip = _resolve_slip(slip_id, box_no, sample_id)
        created = False
        if slip is None:
            slip, message, created = ensure_slip(
                observation_id=observation_id,
                sample_id=sample_id,
                box_no=box_no,
                actor=actor,
            )
            if slip is None:
                return None, message, False
        if slip.get("接收回执编号"):
            same = (
                not receipt_no
                or _blank(receipt_no) == _blank(slip.get("接收回执编号"))
            )
            note = "重复提交" if same else "该盒已有接收回执"
            return (
                slip,
                f"{note}：交接联仍为 {slip['交接联编号']}，回执 {slip['接收回执编号']} "
                f"状态 {slip.get('接收回执状态')}，未新增交接；当前持盒方仍为 "
                f"{slip.get('当前持盒方')}",
                False,
            )
        slip["接收回执编号"] = _blank(receipt_no, _next_credential("RC", slip))
        slip["接收回执状态"] = "待交割"
        if slip.get("交接状态") == STATUS_PENDING:
            slip["交接状态"] = STATUS_CARRIER
            slip["当前持盒方"] = HOLDER_CARRIER
        sample = store.find("sample", int(slip.get("样本ID") or 0)) if slip.get("样本ID") else None
        _append_event(
            slip, "提交接收回执", actor,
            "实验室已验盒号并开出待交割回执，保管员等待落签，未签走实物",
            slip["接收回执编号"],
        )
        _sync_sample(sample, slip)
        _sync_slip(slip)
        return (
            slip,
            f"接收回执 {slip['接收回执编号']} 已登记为待交割，当前持盒方仍为 "
            f"{slip.get('当前持盒方')}",
            created,
        )


def lab_custody(
    *,
    slip_id: int | None = None,
    box_no: str | None = None,
    sample_id: int | None = None,
    actor: str = "实验室保管员",
) -> tuple[dict[str, Any] | None, str, bool]:
    """实验室凭接收回执和采集站授权落签代存，接管实物。"""
    with _LOCK:
        _ensure_ready()
        slip = _resolve_slip(slip_id, box_no, sample_id)
        if slip is None:
            return None, "交接联不存在，无法办理实验室代存", False
        if slip.get("交接状态") == STATUS_LAB:
            return slip, f"交接联 {slip['交接联编号']} 已由实验室接管，重复签收不新增交接", False
        if slip.get("交接状态") == STATUS_RETURNED:
            return None, "样本已退回采集站，不能再由实验室接管", False
        if not slip.get("接收回执编号"):
            return None, "缺少接收回执，实验室不能落签代存", False
        # 若返程司机已实际取走实物，则不允许实验室同时接管。
        if slip.get("退回指示状态") == "已取盒":
            return None, "返程司机已取走实物，同一盒样本不允许再出现第二个持盒方", False

        if slip.get("退回指示状态") == "待取盒":
            slip["退回指示状态"] = "未取盒（改由专车带回）"
        slip["接收回执状态"] = "已落签"
        slip["代存授权"] = "采集站已授权代为封存"
        slip["当前持盒方"] = HOLDER_LAB
        slip["交接状态"] = STATUS_LAB
        slip["交接场景"] = "检测方已接管"
        sample = store.find("sample", int(slip.get("样本ID") or 0)) if slip.get("样本ID") else None
        _append_event(
            slip, "实验室代存签收", actor,
            "实验室凭接收回执落签接管，采集站授权封存；下一趟专车带回采集站共同核对封条",
            slip["接收回执编号"],
        )
        _sync_sample(sample, slip)
        _sync_slip(slip)
        return slip, f"实验室已接管样本盒 {slip['样本盒号']}，当前持盒方：{HOLDER_LAB}", True


def return_to_station(
    *,
    slip_id: int | None = None,
    box_no: str | None = None,
    sample_id: int | None = None,
    seal_no: str | None = None,
    seal_result: str = "一致",
    actor: str = "采集站保管员",
) -> tuple[dict[str, Any] | None, str, bool]:
    """实物退回采集站并核对到站封条，采集站成为唯一持盒方。"""
    with _LOCK:
        _ensure_ready()
        slip = _resolve_slip(slip_id, box_no, sample_id)
        if slip is None:
            return None, "交接联不存在，无法办理退回签收", False
        if slip.get("交接状态") == STATUS_RETURNED:
            return slip, f"样本盒 {slip['样本盒号']} 已退回采集站，重复签收不新增交接", False
        if slip.get("交接状态") not in (STATUS_CARRIER, STATUS_LAB):
            return None, "实物尚未进入承运或实验室接管环节，不能办理退回签收", False

        matched = _blank(seal_result) in ("一致", "已核对一致", "一致（原封条完好）")
        slip["封条号"] = _blank(seal_no, _blank(slip.get("封条号")))
        slip["到站封条核对"] = "已核对一致" if matched else "已核对不一致"
        slip["到站核对时间"] = _now()
        slip["当前持盒方"] = HOLDER_STATION
        slip["交接状态"] = STATUS_RETURNED
        slip["交接场景"] = "已退回采集站"
        slip["abnormal"] = not matched
        if slip.get("接收回执状态") == "待交割":
            slip["接收回执状态"] = "未落签（实物已退回）"
        if slip.get("退回指示状态") == "待取盒":
            slip["退回指示状态"] = "已取盒（随返程车退回）"
        elif slip.get("退回指示状态") == "未取盒（改由专车带回）":
            slip["退回指示状态"] = "已随专车退回"
        sample = store.find("sample", int(slip.get("样本ID") or 0)) if slip.get("样本ID") else None
        _append_event(
            slip, "到站核对封条", actor,
            (
                f"采集站核对原封条 {slip['封条号']}："
                + ("一致，实物退回完成" if matched else "不一致，检测引用继续暂停")
            ),
            slip["封条号"],
        )
        if sample is not None:
            sample["到站封条核对"] = slip["到站封条核对"]
            sample["当前持盒方"] = HOLDER_STATION
        _sync_sample(sample, slip)
        _sync_slip(slip)
        message = (
            f"样本盒 {slip['样本盒号']} 已退回采集站，到站封条核对"
            + ("一致" if matched else "不一致（已标记异常，检测引用继续暂停）")
        )
        return slip, message, True


# ---------------------------------------------------------------------------
# 列表与送检记录核对
# ---------------------------------------------------------------------------

def handover_list(
    *,
    status: str | None = None,
    box_no: str | None = None,
    observation_id: int | None = None,
    sample_id: int | None = None,
    with_events: bool = False,
) -> list[dict[str, Any]]:
    with _LOCK:
        _ensure_ready()
        target_box = _blank(box_no, "")
        if sample_id is not None and not target_box:
            sample = store.find("sample", int(sample_id))
            if sample is not None:
                target_box = _sample_box(sample)
        slips = []
        for slip in _state["slips"]:
            if status and slip.get("交接状态") != status:
                continue
            if target_box and _blank(slip.get("样本盒号")) != target_box:
                continue
            if observation_id is not None and int(slip.get("关联观测ID") or 0) != int(observation_id):
                continue
            slips.append(slip)
        return _view_many(slips, with_events=with_events)


def handover_detail(slip_id: int) -> dict[str, Any] | None:
    with _LOCK:
        _ensure_ready()
        slip = _find_slip(slip_id)
        return _view(slip, with_events=True) if slip is not None else None


def handover_events(
    *, slip_id: int | None = None, box_no: str | None = None
) -> list[dict[str, Any]]:
    """回查历史签收：交接联即使已经退回，凭据与签收事件仍按时间保留。"""
    with _LOCK:
        _ensure_ready()
        slips = []
        if slip_id is not None:
            slip = _find_slip(int(slip_id))
            if slip is not None:
                slips.append(slip)
        elif box_no:
            slips = [
                slip for slip in _state["slips"]
                if _blank(slip.get("样本盒号")) == _blank(box_no)
            ]
        events: list[dict[str, Any]] = []
        for slip in slips:
            events.extend(deepcopy(slip.get("events", [])))
        return sorted(events, key=lambda event: event["event_id"])


def sample_handover_summary(sample_id: int) -> dict[str, Any] | None:
    """送检记录核对：实际持盒人、下一程提盒凭据、到站封条。"""
    with _LOCK:
        _ensure_ready()
        sample = store.find("sample", int(sample_id))
        if sample is None:
            return None
        box = _sample_box(sample)
        slip = _slip_for_box(box)
        observation_id = int(sample.get("linked_observation_id") or 0) or None
        observation = store.find("observation", observation_id) if observation_id else None
        if slip is None:
            return {
                "sample": deepcopy(sample),
                "observation": deepcopy(observation) if observation else None,
                "handover": None,
                "current_holder": _blank(sample.get("当前持盒方"), HOLDER_NONE),
                "status": "未建立交接联",
                "next_pickup_credential": None,
                "seal": {
                    "封条号": _blank(sample.get("封条号")),
                    "到站封条核对": _blank(sample.get("到站封条核对"), "未核对"),
                    "到站核对时间": "",
                },
                "credentials": [],
                "events": [],
                "citation_suspended": bool(sample.get("citation_suspended")),
            }
        _sync_slip(slip)
        credentials = [
            {
                "凭据类型": "退回指示",
                "凭据编号": _blank(slip.get("退回指示编号")),
                "持有人": "返程司机",
                "状态": _blank(slip.get("退回指示状态")),
            },
            {
                "凭据类型": "接收回执",
                "凭据编号": _blank(slip.get("接收回执编号")),
                "持有人": HOLDER_LAB,
                "状态": _blank(slip.get("接收回执状态")),
            },
        ]
        next_pickup: dict[str, Any] | None
        status = slip.get("交接状态")
        if status == STATUS_RETURNED:
            next_pickup = {
                "凭据类型": "到站核对",
                "凭据编号": _blank(slip.get("封条号")),
                "持有人": HOLDER_STATION,
                "状态": _blank(slip.get("到站封条核对")),
            }
        elif status == STATUS_LAB:
            next_pickup = {
                "凭据类型": "代存回执",
                "凭据编号": _blank(slip.get("接收回执编号")),
                "持有人": HOLDER_LAB,
                "状态": _blank(slip.get("接收回执状态")),
                "下一程": "下一趟专车凭专车提盒单带回采集站",
            }
        elif slip.get("退回指示编号"):
            next_pickup = {
                "凭据类型": "退回指示",
                "凭据编号": _blank(slip.get("退回指示编号")),
                "持有人": "返程司机",
                "状态": _blank(slip.get("退回指示状态")),
            }
        else:
            next_pickup = None
        return {
            "sample": deepcopy(sample),
            "observation": deepcopy(observation) if observation else None,
            "handover": _view(slip, with_events=True),
            "current_holder": _blank(slip.get("当前持盒方"), HOLDER_NONE),
            "status": status,
            "next_pickup_credential": next_pickup,
            "seal": {
                "封条号": _blank(slip.get("封条号")),
                "到站封条核对": _blank(slip.get("到站封条核对"), "未核对"),
                "到站核对时间": _blank(slip.get("到站核对时间"), ""),
            },
            "credentials": credentials,
            "events": deepcopy(slip.get("events", [])),
            "citation_suspended": bool(sample.get("citation_suspended")),
        }


def current_holder(box_no: str) -> dict[str, Any] | None:
    with _LOCK:
        _ensure_ready()
        slip = _slip_for_box(box_no)
        if slip is None:
            return None
        return {
            "交接联编号": slip.get("交接联编号"),
            "样本盒号": slip.get("样本盒号"),
            "当前持盒方": slip.get("当前持盒方"),
            "交接状态": slip.get("交接状态"),
            "下一程提盒凭据": _next_pickup_text(slip),
        }


# ---------------------------------------------------------------------------
# 观测复核证据
# ---------------------------------------------------------------------------

def review_evidence(observation_id: int) -> dict[str, Any] | None:
    """按撤疑送检交接联核验观测复核可用证据，并列出暂停引用的检测记录。"""
    with _LOCK:
        _ensure_ready()
        observation = store.find("observation", int(observation_id))
        if observation is None:
            return None
        samples = _samples_for_observation(int(observation_id))
        suspended_records: list[dict[str, Any]] = []
        adoptable_ids: list[int] = []
        evidence: list[dict[str, Any]] = []
        blockers: list[str] = []
        slips: list[dict[str, Any]] = []

        for sample in samples:
            box = _sample_box(sample)
            slip = _slip_for_box(box)
            suspended = bool(sample.get("citation_suspended")) or sample.get("检测引用") == "暂停引用"
            record = {
                "样本ID": sample.get("id"),
                "样本编号": sample.get("样本编号"),
                "样本盒号": box,
                "检测结果": _blank(sample.get("检测结果")),
                "样本状态": _blank(sample.get("样本状态")),
                "检测引用": _blank(sample.get("检测引用"), "可引用"),
                "暂停原因": _blank(sample.get("引用暂停原因"), "撤疑期间暂停引用"),
            }
            if suspended:
                suspended_records.append(record)
            elif int(sample.get("id") or 0):
                adoptable_ids.append(int(sample.get("id")))

            if slip is None:
                if suspended:
                    blockers.append(f"样本盒 {box} 尚未建立撤疑送检交接联")
                continue
            _sync_slip(slip)
            slips.append(_view(slip, with_events=False))
            status = slip.get("交接状态")
            if status != STATUS_RETURNED:
                blockers.append(
                    f"样本盒 {box} 当前由{slip.get('当前持盒方')}持有（{status}），尚未退回采集站"
                )
            elif _blank(slip.get("到站封条核对")) != "已核对一致":
                blockers.append(f"样本盒 {box} 到站封条尚未核对一致，检测引用继续暂停")
            else:
                evidence.append({
                    "类型": "到站封条核对",
                    "内容": f"封条 {slip.get('封条号')} 到站核对一致",
                    "交接联编号": slip.get("交接联编号"),
                })
                for event in slip.get("events", []):
                    if event.get("类型") in ("实验室代存签收", "到站核对封条", "提交接收回执"):
                        evidence.append({
                            "类型": "历史签收",
                            "内容": f"{event['类型']}：{event.get('凭据编号') or '—'}（{event.get('办理人')}）",
                            "交接联编号": slip.get("交接联编号"),
                        })
            if slip.get("退回指示编号"):
                evidence.append({
                    "类型": "退回指示",
                    "内容": f"{slip['退回指示编号']}（{slip.get('退回指示状态')}）",
                    "交接联编号": slip.get("交接联编号"),
                })
            if slip.get("接收回执编号"):
                evidence.append({
                    "类型": "接收回执",
                    "内容": f"{slip['接收回执编号']}（{slip.get('接收回执状态')}）",
                    "交接联编号": slip.get("交接联编号"),
                })

        if not samples:
            blockers = []

        review_ready = not blockers
        if not suspended_records and samples:
            # 没有暂停记录时仍以交接联是否已退回为复核证据。
            review_ready = all(
                _blank(slip.get("到站封条核对")) == "已核对一致"
                for slip in slips
            ) if slips else True
            if slips and not review_ready:
                blockers.append("关联样本尚未完成到站封条核对")
        reasons = blockers if blockers else ["交接联与到站封条核验通过，可办理复核确认"]
        return {
            "observation": deepcopy(observation),
            "samples": deepcopy(samples),
            "handover_slips": slips,
            "current_holders": [
                {
                    "样本盒号": slip.get("样本盒号"),
                    "当前持盒方": slip.get("当前持盒方"),
                    "交接状态": slip.get("交接状态"),
                }
                for slip in slips
            ],
            "available_evidence": evidence,
            "suspended_test_records": suspended_records,
            "adoptable_test_record_ids": adoptable_ids,
            "review_ready": review_ready,
            "blocking_reasons": blockers,
            "reasons": reasons,
            "notice": (
                "复核不得采纳暂停引用的检测记录；先前签收记录保留在交接联历史中可回查。"
            ),
        }


def confirm_review(
    observation_id: int,
    *,
    adopted_test_record_ids: list[int] | None = None,
    remark: str = "",
    actor: str = "保护站",
) -> tuple[dict[str, Any] | None, str]:
    """观测复核确认：先按交接联核验证据，再拒绝任何暂停引用检测记录。"""
    with _LOCK:
        _ensure_ready()
        observation = store.find("observation", int(observation_id))
        if observation is None:
            return None, f"观测记录 {observation_id} 不存在"
        if observation.get("status") == "存疑已复核":
            return observation, "观测记录已完成撤疑复核，重复确认不新增记录"
        if observation.get("status") != "存疑":
            return None, "只有存疑观测需要办理撤疑复核确认"
        evidence = review_evidence(int(observation_id))
        if evidence is None:
            return None, f"观测记录 {observation_id} 不存在"
        if not evidence["review_ready"]:
            return None, "复核证据不足：" + "；".join(evidence["blocking_reasons"])
        adopted = [int(item) for item in (adopted_test_record_ids or [])]
        suspended_ids = {
            int(record["样本ID"]) for record in evidence["suspended_test_records"]
            if record.get("样本ID")
        }
        blocked = sorted(set(adopted) & suspended_ids)
        if blocked:
            return None, (
                "检测记录 " + "、".join(str(item) for item in blocked)
                + " 引用已暂停，复核确认不能采纳"
            )
        linked_ids = {
            int(sample.get("id")) for sample in evidence["samples"] if sample.get("id")
        }
        unknown = sorted(set(adopted) - linked_ids)
        if unknown:
            return None, "检测记录 " + "、".join(str(item) for item in unknown) + " 不是该观测的关联记录"

        slip_ids = [
            slip.get("交接联编号") for slip in evidence["handover_slips"]
            if slip.get("交接联编号")
        ]
        observation["status"] = "存疑已复核"
        observation["pending"] = False
        observation["abnormal"] = False
        observation["复核结论"] = remark or "依据撤疑送检交接联核验，原封条一致，准予复核确认"
        observation["复核交接联编号"] = "、".join(slip_ids) if slip_ids else "—"
        observation["复核排除检测记录"] = (
            "、".join(str(record["样本编号"]) for record in evidence["suspended_test_records"])
            or "—"
        )
        for slip in _state["slips"]:
            if slip.get("交接联编号") in slip_ids:
                _append_event(
                    slip, "观测复核确认", actor,
                    observation["复核结论"] + "；未采纳暂停引用的检测记录",
                    observation["复核交接联编号"],
                )
        return observation, (
            f"观测「{observation.get('观测物种')}」撤疑复核确认完成；"
            f"已排除暂停引用检测记录 {len(evidence['suspended_test_records'])} 条，"
            "历史签收仍可回查"
        )
