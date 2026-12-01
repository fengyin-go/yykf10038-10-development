"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.handover import confirm_review, review_evidence, suspend_citations


class ObservationService(BaseModuleService):
    MODULE = "observation"
    ENTITY = "观测记录"
    OPERATION_TERM = "审核记录"
    LIST_FIELDS = ["观测物种", "观测数量", "发现位置", "生境描述", "观测时间", "观测人员", "观测状态", "备注说明"]
    REQUIRED_FIELDS = ["观测物种", "观测数量", "发现位置"]
    STATUS_ORDER = ["草稿", "待审核", "已确认", "存疑", "存疑已复核"]
    ACTION_RULES = {"审核记录": "已确认", "标记存疑": "存疑", "复核确认": "存疑已复核"}
    NEGATIVE_ACTIONS = ["标记存疑"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """标记存疑时同步暂停检测引用；复核确认前先按交接联核验证据。"""
        entry = self.get_entry(entry_id)
        if action == "标记存疑":
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            entry["status"] = "存疑"
            entry["pending"] = True
            entry["abnormal"] = True
            suspend_citations(entry_id, f"观测「{entry.get('观测物种')}」标记存疑，检测引用暂停")
            return entry, f"{self.ENTITY}已标记存疑，关联检测引用已暂停"
        if action == "复核确认":
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            evidence = review_evidence(entry_id)
            if evidence is None:
                return None, f"观测记录 {entry_id} 不存在"
            if not evidence["review_ready"]:
                return None, "复核证据不足：" + "；".join(evidence["blocking_reasons"])
            return confirm_review(entry_id)
        return super().run_action(entry_id, action)
