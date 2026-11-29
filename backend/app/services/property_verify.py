"""产权核验领域服务：抵押经办核验产权后回写审批待办，补交的证明只用于本案及实际车辆。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import property_workflow as flow


class PropertyVerifyService(BaseModuleService):
    MODULE = "property_verify"
    ENTITY = "产权核验"
    OPERATION_TERM = "核验产权"
    LIST_FIELDS = [
        "关联申请", "案件编号", "车辆识别代号", "产权证号", "核验结果", "核验人",
        "核验日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联申请"]
    STATUS_ORDER = ["待核验", "已核验", "已退回", "核验不通过"]
    ACTION_RULES = {"核验产权": "已核验", "退回补证": "已退回"}
    NEGATIVE_ACTIONS = ["退回补证"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        app = flow.get_application({
            "关联申请": values.get("关联申请"),
            "申请ID": values.get("申请ID"),
            "案件编号": values.get("案件编号"),
        })
        rows = flow._store().rows(self.MODULE)
        entry = {"id": flow._next_id(self.MODULE)}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["申请ID"] = app.get("id") if app else values.get("申请ID")
        entry["案件编号"] = flow.case_no(app) if app else values.get("案件编号")
        entry["核验结果"] = entry.get("核验结果") or "待核验"
        entry["核验人"] = entry.get("核验人") or "抵押登记人"
        entry["核验日期"] = entry.get("核验日期") or "—"
        entry["备注说明"] = entry.get("备注说明") or "补交产权证明待核验"
        rows.append(entry)
        return entry, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        values = values or {}
        application = flow.get_application(entry)
        if application is None:
            return None, "关联申请不存在，无法核验产权"

        if action == "退回补证":
            reason = str(values.get("原因") or values.get("remark") or "产权证明不完整").strip()
            flow.mark_verification_rejected(entry, reason)
            entry["核验日期"] = flow.today()
            entry["备注说明"] = f"已退回补证：{reason}"
            approval = flow.find_approval(application)
            if approval is not None:
                approval["发约状态"] = "待补证"
                approval["缺证原因"] = reason
            return entry, f"产权核验已退回：{reason}"

        # 核验产权：必须先有本案有效的产权证明
        certificate = str(values.get("产权证号") or entry.get("产权证号") or "").strip()
        submitted_vehicle = str(
            values.get("车辆识别代号") or entry.get("车辆识别代号") or ""
        ).strip()
        problem = flow.certificate_problem(application, certificate, submitted_vehicle)
        if problem:
            flow.mark_verification_rejected(entry, problem)
            entry["备注说明"] = f"核验未通过：{problem}"
            approval = flow.find_approval(application)
            if approval is not None:
                approval["发约状态"] = "待补证"
                approval["缺证原因"] = problem
            return None, f"产权核验未通过：{problem}"

        verify_date = str(values.get("核验日期") or "").strip() or flow.today()
        entry["status"] = "已核验"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["产权证号"] = certificate
        entry["车辆识别代号"] = flow.vehicle_id(application)
        entry["核验结果"] = "确权通过"
        entry["核验人"] = str(
            values.get("核验人") or entry.get("核验人") or application.get("抵押登记人") or "抵押登记人"
        )
        entry["核验日期"] = verify_date
        entry["备注说明"] = f"本案车辆产权已核验，证号{certificate}"
        entry["申请ID"] = application.get("id")
        entry["案件编号"] = flow.case_no(application)

        application["产权证号"] = certificate
        application["产权核验"] = "已核验"
        application["产权核验日期"] = verify_date
        flow.sync_collateral_after_verification(application, certificate)

        approval = flow.find_approval(application)
        if approval is not None and approval.get("status") in ("草稿", "审批中"):
            return entry, (
                "产权核验通过，但原审批尚未走完，确权结论未回写；"
                "请先完成审批，不得凭核验结果跳级发约"
            )
        approval = flow.sync_approval_after_verification(application)
        if approval is None:
            return entry, "产权已核验，但未找到原审批待办，暂不能发约"
        # 只有确权结论回写审批之后，审批才同步开放发约。
        from app.services.data_flow import issue_contract_after_verification
        contract = issue_contract_after_verification(application)
        if contract is None:
            return entry, "产权核验通过，已回写原审批待办，但发约未生成"
        approval["pending"] = False
        return entry, (
            f"产权核验通过，确权结论已回写原审批待办，审批已开放发约"
            f"（合同{contract.get('合同编号', '')}）"
        )
