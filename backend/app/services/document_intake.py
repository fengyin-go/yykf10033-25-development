"""收件待办领域服务：抵押登记人或原受理经办任一方可领取，收件归属按案件区分。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import property_workflow as flow


class DocumentIntakeService(BaseModuleService):
    MODULE = "document_intake"
    ENTITY = "收件待办"
    OPERATION_TERM = "领取收件"
    LIST_FIELDS = [
        "关联申请", "案件编号", "材料类型", "抵押登记人", "原受理经办", "可领取人",
        "领取人", "领取状态", "收件状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联申请"]
    STATUS_ORDER = ["待领取", "已领取", "已收件", "已退回"]
    ACTION_RULES = {"领取收件": "已领取", "登记收件": "已收件", "退回材料": "已退回"}
    NEGATIVE_ACTIONS = ["退回材料"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        application = flow.get_application({
            "关联申请": values.get("关联申请"),
            "申请ID": values.get("申请ID"),
            "案件编号": values.get("案件编号"),
        })
        entry = {"id": flow._next_id(self.MODULE)}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["申请ID"] = application.get("id") if application else values.get("申请ID")
        entry["案件编号"] = flow.case_no(application) if application else values.get("案件编号")
        entry["抵押登记人"] = entry.get("抵押登记人") or (
            application.get("抵押登记人") if application else "—"
        )
        entry["原受理经办"] = entry.get("原受理经办") or (
            application.get("受理经办") if application else "—"
        )
        entry["可领取人"] = f"{entry['抵押登记人']}、{entry['原受理经办']}"
        entry["领取人"] = "—"
        entry["领取状态"] = "待领取"
        entry["收件状态"] = entry.get("收件状态") or "待收件"
        entry["备注说明"] = entry.get("备注说明") or "抵押登记人或原受理经办均可领取"
        flow._store().rows(self.MODULE).append(entry)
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

        if action == "领取收件":
            claimant = str(
                values.get("领取人") or values.get("经办人") or values.get("操作人") or ""
            ).strip()
            eligible = {
                str(entry.get("抵押登记人", "")).strip(),
                str(entry.get("原受理经办", "")).strip(),
            }
            eligible.discard("")
            if not claimant:
                return None, "请注明领取人：抵押登记人或原受理经办"
            if claimant not in eligible:
                return None, (
                    f"{claimant} 无权领取本案收件待办，仅限抵押登记人"
                    f"（{entry.get('抵押登记人', '—')}）或原受理经办"
                    f"（{entry.get('原受理经办', '—')}）"
                )
            if entry.get("status") in ("已领取", "已收件") and entry.get("领取人") not in ("—", "", claimant):
                return None, f"该收件待办已由{entry.get('领取人')}领取，无需重复领取"
            entry["领取人"] = claimant
            entry["领取状态"] = "已领取"
            entry["status"] = "已领取"
            entry["pending"] = True
            entry["abnormal"] = False
            entry["备注说明"] = f"{claimant} 领取收件待办；当时仅收到押品照片，产权证明待补交"
            return entry, f"{claimant} 已领取收件待办，产权证明仍待补交"

        if action == "登记收件":
            materials = str(values.get("材料") or values.get("材料类型") or "").strip()
            if "产权" not in materials and "登记证书" not in materials:
                return None, "当前只收到押品照片，产权证明尚未送达，不能登记收件"
            certificate = str(values.get("产权证号") or "").strip()
            if application is not None and certificate:
                problem = flow.certificate_problem(
                    application, certificate, str(values.get("车辆识别代号") or flow.vehicle_id(application))
                )
                if problem:
                    return None, f"收件未登记：{problem}"
            entry["status"] = "已收件"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["收件状态"] = f"已收{materials}"
            entry["备注说明"] = f"已收件：{materials}"
            return entry, f"已登记收件：{materials}"

        entry["status"] = "已退回"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["领取状态"] = "已退回"
        entry["备注说明"] = str(values.get("原因") or "材料不符合要求，已退回")
        return entry, "收件材料已退回"
