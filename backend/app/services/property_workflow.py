"""产权核验与发约的共享规则。

这一层集中判断“本案是否需要抵押/产权核验”，并负责把抵押物、产权核验、
收件待办和审批待办串起来。路由层只做分派，状态判断都留在这里和领域服务里。
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any

import app.store as _store_mod


def _store():
    """动态获取 store，兼容测试里的 importlib.reload。"""
    import app.store as store_mod
    return store_mod.store


def today() -> str:
    return _dt.date.today().isoformat()


def _next_id(module_name: str) -> int:
    rows = _store().rows(module_name)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def application_id_from(value: Any) -> int | None:
    """从“申请#8-孙七”、案件编号或纯数字里解析申请 ID。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"申请#(\d+)", text)
    if match:
        return int(match.group(1))
    if text.startswith("CASE-"):
        for app_row in _store().rows("application"):
            if str(app_row.get("案件编号", "")).strip() == text:
                return int(app_row.get("id"))
        return None
    if text.isdigit():
        return int(text)
    return None


def get_application(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not record:
        return None
    raw_id = record.get("申请ID")
    app_id = int(raw_id) if str(raw_id or "").strip().isdigit() else application_id_from(
        record.get("关联申请")
    )
    if app_id is None:
        app_id = application_id_from(record.get("案件编号"))
    if app_id is None:
        return None
    return _store().find("application", app_id)


def same_application(record: dict[str, Any], application: dict[str, Any]) -> bool:
    raw_id = record.get("申请ID")
    if str(raw_id or "").strip().isdigit():
        return int(raw_id) == int(application.get("id", 0))
    record_case = str(record.get("案件编号", "")).strip()
    app_case = str(application.get("案件编号", "")).strip()
    if record_case and app_case and record_case == app_case:
        return True
    return application_id_from(record.get("关联申请")) == int(application.get("id", 0))


def case_no(application: dict[str, Any]) -> str:
    return str(application.get("案件编号") or f"CASE-{int(application.get('id', 0)):04d}")


NO_COLLATERAL_MARKERS = (
    "无抵押", "无需抵押", "免抵押", "无担保", "纯信用", "信用贷款", "信用贷",
)


def collateral_mode(application: dict[str, Any]) -> str:
    return str(application.get("抵押方式", "")).strip()


def is_no_collateral(application: dict[str, Any]) -> bool:
    """显式确认不用抵押的申请：缺产权号也不应阻断。"""
    mode = collateral_mode(application)
    return any(marker in mode for marker in NO_COLLATERAL_MARKERS)


def is_explicit_collateral(application: dict[str, Any]) -> bool:
    """显式配置了抵押方式（区别于历史数据里的空值）。"""
    return bool(collateral_mode(application)) and not is_no_collateral(application)


def requires_property_verify(application: dict[str, Any]) -> bool:
    """需要抵押的贷款，必须取得本案有效的产权核验结果。"""
    if not is_explicit_collateral(application):
        return False
    flag = str(application.get("需产权核验", "")).strip()
    if flag in ("是", "需要", "true", "True", "1"):
        return True
    if flag in ("否", "不需要", "false", "False", "0"):
        return False
    return any(keyword in collateral_mode(application) for keyword in
               ("车辆", "抵押", "房产", "产权", "地产"))


def vehicle_id(application: dict[str, Any]) -> str:
    return str(
        application.get("车辆识别代号")
        or application.get("车架号")
        or ""
    ).strip()


def expected_certificate(application: dict[str, Any]) -> str:
    """车辆登记系统里留存的证书编号，用来识别客户带来的错误产权号。"""
    return str(
        application.get("车辆登记证书号")
        or application.get("备案产权证号")
        or ""
    ).strip()


def rows_for(module: str, application: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row for row in _store().rows(module)
        if same_application(row, application)
    ]


def latest_for(module: str, application: dict[str, Any]) -> dict[str, Any] | None:
    rows = rows_for(module, application)
    return rows[-1] if rows else None


def certificate_used_elsewhere(certificate: str, application: dict[str, Any]) -> bool:
    """同一份产权证明只能用于对应的申请及实际车辆。"""
    certificate = str(certificate or "").strip()
    if not certificate:
        return False
    for verify in _store().rows("property_verify"):
        if str(verify.get("产权证号", "")).strip() != certificate:
            continue
        if verify.get("status") != "已核验":
            continue
        if same_application(verify, application):
            continue
        return True
    return False


def valid_verification(application: dict[str, Any]) -> dict[str, Any] | None:
    """返回本案可用的产权核验结果；空草稿、别的案件或错车证明都不算。"""
    if not requires_property_verify(application):
        return None
    app_vehicle = vehicle_id(application)
    expected = expected_certificate(application)
    for verify in rows_for("property_verify", application):
        if verify.get("status") != "已核验":
            continue
        result = str(verify.get("核验结果", "")).strip()
        if not any(result.startswith(prefix) for prefix in ("确权通过", "核验通过", "通过")):
            continue
        certificate = str(verify.get("产权证号", "")).strip()
        if not certificate:
            continue
        if app_vehicle and str(verify.get("车辆识别代号", "")).strip() != app_vehicle:
            continue
        if expected and certificate != expected:
            continue
        if certificate_used_elsewhere(certificate, application):
            continue
        return verify
    return None


def certificate_problem(application: dict[str, Any], certificate: str, submitted_vehicle: str) -> str:
    """校验补交/核验的产权证明，返回空串表示通过，否则返回原因。"""
    certificate = str(certificate or "").strip()
    submitted_vehicle = str(submitted_vehicle or "").strip()
    app_vehicle = vehicle_id(application)
    expected = expected_certificate(application)
    if not certificate:
        return "产权证号为空，空草稿不能替代产权证明"
    if app_vehicle and submitted_vehicle and submitted_vehicle != app_vehicle:
        return "车辆识别代号与本案实际车辆不一致，产权证明不能跨案使用"
    if app_vehicle and not submitted_vehicle:
        return "缺少本案车辆识别代号，无法确认产权证明归属"
    if expected and certificate != expected:
        return "产权证号与本案车辆登记信息不一致，请补交实际产权证明"
    if certificate_used_elsewhere(certificate, application):
        return "该产权证明已用于其他申请，不能借用"
    return ""


def ensure_collateral(application: dict[str, Any], approval_id: int | None = None,
                      pending_supplement: bool = False) -> dict[str, Any]:
    existing = latest_for("collateral", application)
    if existing is not None:
        if pending_supplement and existing.get("status") in ("草稿", "待补"):
            existing["status"] = "待补"
            existing["pending"] = True
            existing["abnormal"] = True
            existing["权属状态"] = "待补产权证明"
            existing["产权核验结果"] = existing.get("产权核验结果") or "待核验"
        return existing
    mode = collateral_mode(application)
    if "车辆" in mode:
        collateral_type = "车辆"
    elif "房产" in mode or "地产" in mode:
        collateral_type = "房产"
    else:
        collateral_type = "抵押物"
    entry = {
        "id": _next_id("collateral"),
        "status": "待补" if pending_supplement else "草稿",
        "pending": True,
        "abnormal": pending_supplement,
        "关联申请": f"申请#{application.get('id')}-{application.get('申请人', '')}",
        "申请ID": application.get("id"),
        "案件编号": case_no(application),
        "抵押物类型": collateral_type,
        "评估价值": "待评估",
        "抵押率": "—",
        "登记日期": today(),
        "解押日期": "—",
        "权属状态": "待补产权证明" if pending_supplement else "待登记",
        "产权证号": str(application.get("产权证号", "") or ""),
        "车辆识别代号": vehicle_id(application),
        "产权核验结果": "待核验" if pending_supplement else "未核验",
        "备注说明": (
            f"由审批#{approval_id}通过自动关联，产权证明待补"
            if pending_supplement else
            f"由审批#{approval_id}通过自动关联"
        ) if approval_id is not None else "抵押物待登记",
    }
    _store().rows("collateral").append(entry)
    return entry


def ensure_verification(application: dict[str, Any]) -> dict[str, Any]:
    """为需要产权核验的案件准备一条待核验记录，作为补正入口。"""
    for verify in rows_for("property_verify", application):
        if verify.get("status") in ("待核验", "已退回", "核验不通过"):
            return verify
    entry = {
        "id": _next_id("property_verify"),
        "status": "待核验",
        "pending": True,
        "abnormal": False,
        "关联申请": f"申请#{application.get('id')}-{application.get('申请人', '')}",
        "申请ID": application.get("id"),
        "案件编号": case_no(application),
        "车辆识别代号": vehicle_id(application),
        "产权证号": str(application.get("产权证号", "") or ""),
        "核验结果": "待核验",
        "核验人": str(application.get("抵押登记人") or "抵押登记人"),
        "核验日期": "—",
        "备注说明": "审批待补：请补交本案实际产权证明后核验",
    }
    _store().rows("property_verify").append(entry)
    return entry


def ensure_intake(application: dict[str, Any]) -> dict[str, Any]:
    """为需要产权证明的案件准备收件待办，抵押登记人或原受理经办均可领取。"""
    existing = latest_for("document_intake", application)
    if existing is not None:
        return existing
    if not requires_property_verify(application):
        return {}
    registrant = str(application.get("抵押登记人") or "抵押登记人")
    intake_handler = str(application.get("受理经办") or "原受理经办")
    entry = {
        "id": _next_id("document_intake"),
        "status": "待领取",
        "pending": True,
        "abnormal": False,
        "关联申请": f"申请#{application.get('id')}-{application.get('申请人', '')}",
        "申请ID": application.get("id"),
        "案件编号": case_no(application),
        "材料类型": "车辆产权证明",
        "抵押登记人": registrant,
        "原受理经办": intake_handler,
        "可领取人": f"{registrant}、{intake_handler}",
        "领取人": "—",
        "领取状态": "待领取",
        "收件状态": "已收押品照片",
        "备注说明": "仅收到押品照片，产权证明待补交",
    }
    _store().rows("document_intake").append(entry)
    return entry


def find_approval(application: dict[str, Any]) -> dict[str, Any] | None:
    return latest_for("approval", application)


def contract_for(application: dict[str, Any]) -> dict[str, Any] | None:
    return latest_for("contract", application)


def create_contract(application: dict[str, Any], approval_id: int | None = None,
                    note: str = "") -> dict[str, Any]:
    existing = contract_for(application)
    if existing is not None:
        return existing
    try:
        amount = float(application.get("贷款金额", 0) or 0)
    except (TypeError, ValueError):
        amount = 0
    entry = {
        "id": _next_id("contract"),
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "关联申请": f"申请#{application.get('id')}-{application.get('申请人', '')}",
        "申请ID": application.get("id"),
        "案件编号": case_no(application),
        "合同编号": f"CONT-{_next_id('contract'):04d}",
        "借款金额": amount,
        "年利率": "待定",
        "还款方式": "等额本息",
        "签约日期": today(),
        "合同状态": "待签订",
        "发约来源": f"审批#{approval_id}" if approval_id is not None else "审批",
        "备注说明": note or (
            f"由审批#{approval_id}通过自动发约" if approval_id is not None else "发约生成"
        ),
    }
    _store().rows("contract").append(entry)
    return entry


def sync_approval_after_verification(application: dict[str, Any]) -> dict[str, Any] | None:
    """产权经办核验通过后，把确权结论回写到原审批待办，开放发约。

    只回写已经走到"待补证"或"已通过"的审批；审批还在审批中的案件不能靠
    核验结果直接变成已通过，否则就是缺证明的抵押件跳级。
    """
    approval = find_approval(application)
    if approval is None:
        return None
    if approval.get("status") not in ("待补证", "已通过"):
        return None
    approval["status"] = "已通过"
    approval["pending"] = True
    approval["abnormal"] = False
    approval["审批结果"] = "通过（产权已核验）"
    approval["发约状态"] = "可发约"
    approval["确权结论"] = "产权核验通过"
    approval["缺证原因"] = ""
    approval["待补原因"] = ""
    approval["发约失败原因"] = ""
    approval["下一节点"] = "发约"
    origin = str(approval.get("备注说明", "")).strip()
    extra = f"产权核验#{latest_for('property_verify', application).get('id') if latest_for('property_verify', application) else '—'}通过，回写确权结论"
    if extra not in origin:
        approval["备注说明"] = f"{origin}；{extra}" if origin else extra
    return approval


def mark_verification_rejected(verify: dict[str, Any], reason: str) -> None:
    verify["status"] = "核验不通过"
    verify["pending"] = False
    verify["abnormal"] = True
    verify["核验结果"] = f"核验不通过：{reason}"
    verify["核验日期"] = today()


def verification_view(application: dict[str, Any]) -> dict[str, Any]:
    """给审批主管/另一个经办查看同一案件的处理进展。"""
    if application is None:
        return {}
    approval = find_approval(application)
    verify = latest_for("property_verify", application)
    intake = latest_for("document_intake", application)
    collateral = latest_for("collateral", application)
    return {
        "申请ID": application.get("id"),
        "申请人": application.get("申请人"),
        "案件编号": case_no(application),
        "抵押方式": collateral_mode(application),
        "需产权核验": requires_property_verify(application),
        "申请状态": application.get("status"),
        "审批单": approval.get("id") if approval else None,
        "审批状态": approval.get("status") if approval else None,
        "发约状态": approval.get("发约状态") if approval else None,
        "缺证原因": approval.get("缺证原因") if approval else "",
        "确权结论": approval.get("确权结论") if approval else "",
        "产权证号": application.get("产权证号", ""),
        "车辆识别代号": vehicle_id(application),
        "收件待办": intake.get("id") if intake else None,
        "可领取人": intake.get("可领取人") if intake else "",
        "领取人": intake.get("领取人") if intake else "",
        "收件状态": intake.get("收件状态") if intake else "",
        "抵押物": collateral.get("id") if collateral else None,
        "抵押物状态": collateral.get("status") if collateral else None,
        "产权核验": verify.get("id") if verify else None,
        "核验结果": verify.get("核验结果") if verify else "",
    }


def sync_collateral_after_verification(application: dict[str, Any], certificate: str) -> None:
    collateral = latest_for("collateral", application)
    if collateral is None:
        return
    collateral["产权证号"] = certificate
    collateral["车辆识别代号"] = vehicle_id(application)
    collateral["产权核验结果"] = "已核验"
    collateral["权属状态"] = "产权已核验待登记"
    if collateral.get("status") == "待补":
        collateral["status"] = "待审核"
        collateral["pending"] = True
    collateral["abnormal"] = False
