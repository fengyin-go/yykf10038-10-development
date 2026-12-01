"""撤疑送检交接联：领域规则与 API 集成测试。

覆盖：双重在途凭据、唯一持盒方、状态区分、重复回执幂等、
暂停引用的检测记录不可采纳、历史签收回查。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.seed import SEED_ROWS
from app.services import handover
from app.store import store


@pytest.fixture(autouse=True)
def clean_state():
    """每个用例前重建示例数据与交接联，避免内存状态互相污染。"""
    for name, rows in SEED_ROWS.items():
        store._tables[name] = [dict(row) for row in rows]
    handover.reset_handover_state()
    yield
    handover.reset_handover_state()


def _slip(client: TestClient, box_no: str = "BOX-2026-002") -> dict:
    resp = client.get("/api/handover", params={"box_no": box_no})
    body = resp.json()
    assert body["ok"] is True
    return body["items"][0]


def _count_slips(client: TestClient, box_no: str) -> int:
    return client.get("/api/handover", params={"box_no": box_no}).json()["total"]


class TestHandoverIdentity:
    def test_same_box_has_single_slip(self, client: TestClient):
        """同一盒样本重复打开交接联沿用原联，不新增。"""
        first = client.post("/api/handover/open", params={"sample_id": 2}).json()
        second = client.post("/api/handover/1/receipt", params={"receipt_no": "RC-2026-002"}).json()
        assert first["entry"]["交接联编号"] == "HS-2026-001"
        assert second["entry"]["交接联编号"] == "HS-2026-001"
        assert _count_slips(client, "BOX-2026-002") == 1

    def test_two_in_transit_credentials_do_not_transfer_custody(self, client: TestClient):
        """返程司机与实验室保管员都只有凭据，谁都还没签走实物。"""
        slip = _slip(client)
        assert slip["交接状态"] == "承运中"
        assert slip["当前持盒方"] == "运输员"
        assert slip["退回指示状态"] == "待取盒"
        assert slip["接收回执状态"] == "待交割"

    def test_duplicate_receipt_is_idempotent(self, client: TestClient):
        """重复提交接收回执不新增交接，也不改变持盒方。"""
        before = _slip(client)
        first = client.post("/api/handover/1/receipt", params={"receipt_no": "RC-2026-002"}).json()
        second = client.post("/api/handover/1/receipt", params={"receipt_no": "RC-2026-002"}).json()
        assert first["entry"]["当前持盒方"] == "运输员"
        assert second["entry"]["当前持盒方"] == "运输员"
        assert _count_slips(client, "BOX-2026-002") == 1
        assert before["接收回执编号"] == "RC-2026-002"
        events = client.get("/api/handover/1/events").json()["events"]
        assert sum(1 for event in events if event["类型"] == "提交接收回执") == 1

    def test_duplicate_return_instruction_is_idempotent(self, client: TestClient):
        """重复发出退回指示不新增凭据。"""
        first = client.post("/api/handover/1/return-instruction").json()
        second = client.post("/api/handover/1/return-instruction").json()
        assert first["entry"]["退回指示编号"] == second["entry"]["退回指示编号"]
        events = client.get("/api/handover/1/events").json()["events"]
        assert sum(1 for event in events if event["类型"] == "发出退回指示") == 1


class TestDistinctStates:
    def test_carrier_lab_returned_are_distinguishable(self, client: TestClient):
        """承运中 → 实验室已接管 → 已退回，三种状态与持盒方可区分。"""
        assert _slip(client)["交接状态"] == "承运中"
        lab = client.post("/api/handover/1/lab-custody").json()
        assert lab["ok"] is True
        assert lab["entry"]["当前持盒方"] == "实验室保管员"
        assert lab["entry"]["交接状态"] == "实验室已接管"
        assert lab["entry"]["交接场景"] == "检测方已接管"

        back = client.post(
            "/api/handover/1/station-return", params={"seal_result": "一致"}
        ).json()
        assert back["ok"] is True
        assert back["entry"]["当前持盒方"] == "采集站"
        assert back["entry"]["交接状态"] == "已退回"
        assert back["entry"]["到站封条核对"] == "已核对一致"

    def test_lab_cannot_take_custody_without_receipt(self, client: TestClient):
        handover.reset_handover_state()
        store.find("sample", 2)["status"] = "退回中"
        slip, _, _ = handover.ensure_slip(sample_id=2)
        slip["接收回执编号"] = ""
        _, message, ok = handover.lab_custody(slip_id=1)
        assert ok is False
        assert "接收回执" in message

    def test_two_boxes_never_share_holder_record(self, client: TestClient):
        """样本盒 1 建立交接时不应影响样本盒 2 的持盒方。"""
        client.post("/api/handover/open", params={"sample_id": 1})
        box1 = _slip(client, "BOX-SAMP-2026-001")
        assert box1["当前持盒方"] == "运输员"
        assert _slip(client)["当前持盒方"] == "运输员"


class TestReviewEvidence:
    def test_review_blocked_until_seal_checked(self, client: TestClient):
        """未退回采集站前，复核证据不足。"""
        evidence = client.get("/api/handover/observation/3/review-evidence").json()
        assert evidence["review_ready"] is False
        assert evidence["suspended_test_records"]
        assert any("尚未退回采集站" in reason for reason in evidence["blocking_reasons"])

        resp = client.post("/api/observation/3/actions", json={"action": "复核确认"}).json()
        assert resp["ok"] is False

    def test_suspended_record_rejected_on_confirm(self, client: TestClient):
        """即使已退回，也不能采纳暂停引用的检测记录。"""
        client.post("/api/handover/1/station-return", params={"seal_result": "一致"})
        evidence = client.get("/api/handover/observation/3/review-evidence").json()
        assert evidence["review_ready"] is True
        resp = client.post(
            "/api/handover/1/review-confirm", params={"adopted_test_record_ids": "2"}
        ).json()
        assert resp["ok"] is False
        assert "引用已暂停" in resp["message"]

    def test_review_confirm_without_suspended_records(self, client: TestClient):
        client.post("/api/handover/1/station-return", params={"seal_result": "一致"})
        resp = client.post("/api/handover/1/review-confirm").json()
        assert resp["ok"] is True
        assert resp["entry"]["status"] == "存疑已复核"
        assert resp["entry"]["复核交接联编号"] == "HS-2026-001"

    def test_seal_mismatch_keeps_suspension(self, client: TestClient):
        client.post("/api/handover/1/station-return", params={"seal_result": "不一致"})
        evidence = client.get("/api/handover/observation/3/review-evidence").json()
        assert evidence["review_ready"] is False
        assert any("封条" in reason for reason in evidence["blocking_reasons"])


class TestLookupsAndHistory:
    def test_sample_lookup_shows_holder_next_pickup_and_seal(self, client: TestClient):
        body = client.get("/api/handover/sample/2").json()
        assert body["current_holder"] == "运输员"
        assert body["next_pickup_credential"]["凭据编号"] == "RT-2026-002"
        assert body["seal"]["到站封条核对"] == "未核对"
        assert body["citation_suspended"] is True

    def test_box_holder_lookup(self, client: TestClient):
        body = client.get("/api/handover/box/BOX-2026-002/holder").json()
        assert body["当前持盒方"] == "运输员"

    def test_history_reviewable_after_return(self, client: TestClient):
        """先前签收在退回后仍能回查。"""
        client.post("/api/handover/1/lab-custody")
        client.post("/api/handover/1/station-return", params={"seal_result": "一致"})
        events = client.get("/api/handover/1/events").json()["events"]
        kinds = [event["类型"] for event in events]
        assert "实验室代存签收" in kinds
        assert "到站核对封条" in kinds
        assert len(events) >= 5

    def test_unknown_slip_404(self, client: TestClient):
        assert client.get("/api/handover/999").status_code == 404
