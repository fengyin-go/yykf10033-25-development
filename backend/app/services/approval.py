"""审批流程领域服务：审批通过后发约，缺产权证明时生成待补入口而不跳级。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import property_workflow as flow


class ApprovalService(BaseModuleService):
    MODULE = "approval"
    ENTITY = "审批单"
    OPERATION_TERM = "审批通过"
    LIST_FIELDS = ["关联申请", "审批节点", "审批人员", "审批意见", "审批时间", "审批结果", "下一节点", "备注说明"]
    REQUIRED_FIELDS = ["关联申请", "审批节点", "审批人员"]
    STATUS_ORDER = ["草稿", "审批中", "待补证", "已通过", "已拒绝"]
    ACTION_RULES = {"审批通过": "已通过", "审批拒绝": "已拒绝", "退回补充": "审批中"}
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "审批通过":
            return self._approve(entry)
        result = super().run_action(entry_id, action, values)
        return result

    def _approve(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        application = flow.get_application(entry)
        if application is None:
            # 历史样例数据没有可解析的申请，保留原有审批通过行为。
            entry["status"] = "已通过"
            entry["pending"] = True
            entry["abnormal"] = False
            entry["审批结果"] = "批准放款"
            from app.services.data_flow import run_flow_for_action
            run_flow_for_action(self.MODULE, entry["id"], entry["status"])
            return entry, "审批单已审批通过"

        if flow.requires_property_verify(application):
            verification = flow.valid_verification(application)
            if verification is None:
                reason = self._missing_reason(application)
                entry["status"] = "待补证"
                entry["pending"] = True
                entry["abnormal"] = True
                entry["审批结果"] = "待补产权证明"
                entry["缺证原因"] = reason
                entry["待补原因"] = reason
                entry["发约失败原因"] = reason
                entry["发约状态"] = "待补证"
                entry["下一节点"] = "产权核验"
                entry["备注说明"] = (
                    f"{entry.get('备注说明', '')}；审批通过未完成：{reason}".strip("；")
                )
                collateral = flow.ensure_collateral(
                    application, approval_id=entry["id"], pending_supplement=True)
                verify_entry = flow.ensure_verification(application)
                intake = flow.ensure_intake(application)
                extra = ""
                if intake:
                    extra = f"；收件待办#{intake['id']}已生成，抵押登记人或原受理经办可领取"
                return entry, (
                    f"审批通过未完成：{reason}。已生成待补入口"
                    f"（产权核验#{verify_entry['id']}、抵押物#{collateral['id']}）{extra}；"
                    "空草稿不能替代产权证明，补齐前不能发约"
                )

        entry["status"] = "已通过"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["审批结果"] = "批准放款"
        entry["缺证原因"] = ""
        entry["下一节点"] = "合同签订"
        from app.services.data_flow import run_flow_for_action
        run_flow_for_action(self.MODULE, entry["id"], entry["status"])
        if flow.is_no_collateral(application):
            entry["发约状态"] = "已发约"
            entry["备注说明"] = (
                f"{entry.get('备注说明', '')}；已确认按无抵押产品承做，无需产权号".strip("；")
            )
            return entry, "审批通过：已确认无抵押承做，已照常发约（无需产权证明）"
        entry["发约状态"] = "已发约"
        return entry, "审批单已审批通过并发约"

    def _missing_reason(self, application: dict[str, Any]) -> str:
        certificate = str(application.get("产权证号") or "").strip()
        if not certificate:
            return (
                "缺少本案产权证明：申请未提供产权证号，抵押物仅有空草稿，"
                "需补交本案实际车辆产权证明并完成产权核验"
            )
        verify = flow.latest_for("property_verify", application)
        if verify is not None and verify.get("status") == "核验不通过":
            detail = str(verify.get("核验结果", "")).replace("核验不通过：", "").strip()
            return f"产权核验未通过：{detail or '产权证明无效'}"
        return "本案尚无有效的产权核验结果，不能发约"
