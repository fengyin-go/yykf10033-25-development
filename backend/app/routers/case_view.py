"""案件视图接口：任一经办按案件编号或申请 ID 查看同一份案件的全部处理进展。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import property_workflow as flow

router = APIRouter(prefix="/api", tags=["案件视图"])


def _resolve(ref: str) -> dict[str, Any] | None:
    text = str(ref).strip()
    if text.isdigit():
        return flow._store().find("application", int(text))
    app_id = flow.application_id_from(text)
    if app_id is not None:
        return flow._store().find("application", app_id)
    for row in flow._store().rows("application"):
        if str(row.get("案件编号", "")).strip() == text:
            return row
    return None


@router.get("/cases/{ref}")
def get_case(ref: str) -> dict[str, Any]:
    application = _resolve(ref)
    if application is None:
        raise HTTPException(status_code=404, detail=f"案件 {ref} 不存在")
    view = flow.verification_view(application)
    view["关联收件待办"] = flow.rows_for("document_intake", application)
    view["关联产权核验"] = flow.rows_for("property_verify", application)
    view["关联抵押物"] = flow.rows_for("collateral", application)
    view["关联审批"] = flow.rows_for("approval", application)
    view["关联合同"] = flow.rows_for("contract", application)
    return view
