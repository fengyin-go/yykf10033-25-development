"""产权核验与发约门禁测试。

覆盖：缺产权证明的审批不得直接发约、无抵押案件照常办理、收件待办领取权限、
产权证明只能用于本案实际车辆、确权结论回写审批后同步开放发约。
"""
from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app.seed as seed_mod
import app.store as store_mod


def _reload_store():
    importlib.reload(seed_mod)
    importlib.reload(store_mod)
    from app.store import store
    return store


def _run_tests():
    results = {"pass": 0, "fail": 0, "errors": []}

    def check(condition, msg):
        if condition:
            results["pass"] += 1
        else:
            results["fail"] += 1
            results["errors"].append(msg)
            print(f"  FAIL: {msg}")

    from app.services import service_for
    from app.services import property_workflow as flow

    # ---------- 1. 缺产权证明的审批：生成待补结果且不发约 ----------
    print("=== Test 1: 缺产权证明的审批不直接产生抵押草稿/合同 ===")
    store = _reload_store()
    appr_svc = service_for("approval")
    contract_before = len(store.rows("contract"))
    entry, msg = appr_svc.run_action(9, "审批通过")
    app8 = store.find("application", 8)
    check(entry is not None, f"Test1: 审批动作应返回结果 ({msg})")
    check(entry["status"] == "待补证", f"Test1: 缺产权证明应为待补证 (got {entry['status']})")
    check(bool(entry.get("缺证原因")), "Test1: 审批应说明缺证原因")
    check("产权" in entry.get("缺证原因", ""), f"Test1: 缺证原因应指向产权 ({entry.get('缺证原因')})")
    check(len(store.rows("contract")) == contract_before, "Test1: 缺产权证明不得生成合同")
    collateral = flow.latest_for("collateral", app8)
    check(collateral is not None and collateral["status"] == "待补",
          f"Test1: 抵押物应为待补而不是空草稿 (got {collateral and collateral['status']})")
    verify_rows = flow.rows_for("property_verify", app8)
    check(len(verify_rows) == 1 and verify_rows[0]["status"] == "待核验",
          "Test1: 应生成产权核验待办作为补正入口")
    intake_rows = flow.rows_for("document_intake", app8)
    check(len(intake_rows) == 1, "Test1: 应生成收件待办")
    check(flow.valid_verification(app8) is None, "Test1: 没有核验结果时不得视为有效证明")

    # ---------- 2. 无抵押案件照常办理，不被缺产权号阻断 ----------
    print("=== Test 2: 无抵押产品案件照常发约 ===")
    store2 = _reload_store()
    appr_svc = service_for("approval")
    contract_before = len(store2.rows("contract"))
    entry, msg = appr_svc.run_action(10, "审批通过")
    app11 = store2.find("application", 11)
    check(entry is not None, f"Test2: 无抵押案审批应成功 ({msg})")
    check(entry["status"] == "已通过", f"Test2: 无抵押案应通过 (got {entry['status']})")
    check("无抵押" in msg, f"Test2: 返回应说明按无抵押承做 (got {msg})")
    contracts = flow.rows_for("contract", app11)
    check(len(contracts) == 1 and contracts[0]["借款金额"] == 20.0,
          f"Test2: 无抵押案应生成合同且金额正确 ({contracts})")
    check(not flow.rows_for("property_verify", app11), "Test2: 无抵押案不应生成产权核验")
    check(not flow.rows_for("document_intake", app11), "Test2: 无抵押案不应生成收件待办")

    # ---------- 3. 收件待办：两种经办都有权，其他人无权 ----------
    print("=== Test 3: 收件待办领取权限 ===")
    store3 = _reload_store()
    service_for("approval").run_action(9, "审批通过")
    intake = service_for("document_intake")
    intake_id = flow.rows_for("document_intake", store3.find("application", 8))[0]["id"]
    bad, bad_msg = intake.run_action(intake_id, "领取收件", {"领取人": "客户经理Z"})
    check(bad is None, "Test3: 非两种经办不得领取")
    check("无权" in bad_msg or "仅限" in bad_msg, f"Test3: 应说明无权原因 ({bad_msg})")
    good, good_msg = intake.run_action(intake_id, "领取收件", {"领取人": "客户经理A"})
    check(good is not None and good["领取人"] == "客户经理A", f"Test3: 原受理经办可领取 ({good_msg})")

    store3b = _reload_store()
    service_for("approval").run_action(9, "审批通过")
    intake_id = flow.rows_for("document_intake", store3b.find("application", 8))[0]["id"]
    good, good_msg = service_for("document_intake").run_action(
        intake_id, "领取收件", {"领取人": "抵押登记人甲"})
    check(good is not None and good["领取人"] == "抵押登记人甲",
          f"Test3: 抵押登记人同样可领取 ({good_msg})")

    # ---------- 4. 错误产权号 / 空草稿不能替代证明 ----------
    print("=== Test 4: 错误产权号不能完成核验 ===")
    store4 = _reload_store()
    service_for("approval").run_action(9, "审批通过")
    app8 = store4.find("application", 8)
    verify = service_for("property_verify")
    verify_id = flow.rows_for("property_verify", app8)[0]["id"]
    bad, bad_msg = verify.run_action(verify_id, "核验产权", {"产权证号": "CL-WRONG-9999"})
    check(bad is None, "Test4: 错误产权号不得核验通过")
    check("不一致" in bad_msg or "实际产权" in bad_msg, f"Test4: 应说明证号不符 ({bad_msg})")
    check(flow.valid_verification(app8) is None, "Test4: 错误产权号不能视为有效证明")
    entry, _ = service_for("approval").run_action(9, "审批通过")
    check(entry["status"] == "待补证", "Test4: 错误核验后审批仍应待补证")
    check(not flow.rows_for("contract", app8), "Test4: 仍不得发约")

    # 空产权号的“已核验”草稿是无效的
    store4.rows("property_verify").append({
        "id": 99, "status": "已核验", "pending": False, "abnormal": False,
        "关联申请": "申请#8-孙七", "申请ID": 8, "案件编号": "CASE-0008",
        "车辆识别代号": "LVSHCAMB4PE012345", "产权证号": "", "核验结果": "确权通过",
        "核验人": "x", "核验日期": "2026-11-29", "备注说明": "",
    })
    check(flow.valid_verification(app8) is None, "Test4: 空产权号的已核验记录无效")

    # ---------- 5. 补交正确产权证明后回写审批并发约 ----------
    print("=== Test 5: 正确产权证明回写审批并开放发约 ===")
    store5 = _reload_store()
    service_for("approval").run_action(9, "审批通过")
    app8 = store5.find("application", 8)
    verify_id = flow.rows_for("property_verify", app8)[0]["id"]
    entry, msg = service_for("property_verify").run_action(
        verify_id, "核验产权",
        {"核验人": "抵押登记人甲", "产权证号": "CL-DJ-2026-0088",
         "车辆识别代号": "LVSHCAMB4PE012345"})
    check(entry is not None and entry["status"] == "已核验", f"Test5: 正确证明应核验通过 ({msg})")
    approval = store5.find("approval", 9)
    check(approval["status"] == "已通过", f"Test5: 审批应回写为已通过 (got {approval['status']})")
    check(approval.get("确权结论") == "产权核验通过", "Test5: 审批应带确权结论")
    check(not approval.get("缺证原因"), "Test5: 回写后缺证原因应清空")
    contracts = flow.rows_for("contract", app8)
    check(len(contracts) == 1, f"Test5: 审批开放发约后应有合同 ({len(contracts)})")
    check(contracts and contracts[0]["借款金额"] == 60.0, "Test5: 合同金额应为申请金额")
    collateral = flow.latest_for("collateral", app8)
    check(collateral["产权核验结果"] == "已核验", "Test5: 抵押物应记录核验结果")
    check(collateral.get("产权证号") == "CL-DJ-2026-0088", "Test5: 抵押物应记录产权证号")

    # ---------- 6. 产权证明不能跨案借用 ----------
    print("=== Test 6: 产权证明只能用于本案实际车辆 ===")
    store6 = _reload_store()
    app_svc = service_for("application")
    other_app, _ = app_svc.create_entry({
        "申请人": "钱十一", "身份证号": "APPL-0012", "贷款金额": 40.0,
        "备注说明": "第二辆车辆抵押", "案件编号": "CASE-0012",
        "抵押方式": "车辆抵押", "需产权核验": "是", "产权证号": "",
        "车辆识别代号": "LVSHCAMB4PE099999",
        "车辆登记证书号": "CL-DJ-2026-0099",
        "抵押登记人": "抵押登记人丙", "受理经办": "客户经理C",
    })
    other_appr, _ = service_for("approval").create_entry({
        "关联申请": f"申请#{other_app['id']}-钱十一", "审批节点": "终审", "审批人员": "审批主管A"})
    other_appr["申请ID"] = other_app["id"]
    other_appr["案件编号"] = "CASE-0012"
    entry, _ = service_for("approval").run_action(other_appr["id"], "审批通过")
    check(entry["status"] == "待补证", "Test6: 第二车案件同样待补证")

    # 先核验第一案
    service_for("approval").run_action(9, "审批通过")
    app8 = store6.find("application", 8)
    verify_id = flow.rows_for("property_verify", app8)[0]["id"]
    service_for("property_verify").run_action(
        verify_id, "核验产权", {"产权证号": "CL-DJ-2026-0088",
                             "车辆识别代号": "LVSHCAMB4PE012345"})

    other_verify_id = flow.rows_for("property_verify", other_app)[0]["id"]
    bad, bad_msg = service_for("property_verify").run_action(
        other_verify_id, "核验产权", {"产权证号": "CL-DJ-2026-0088",
                                   "车辆识别代号": "LVSHCAMB4PE099999"})
    check(bad is None, "Test6: 不能借用另一案的产权证明")
    check("不一致" in bad_msg or "不能借用" in bad_msg,
          f"Test6: 应说明证号与本案车辆不符 ({bad_msg})")
    bad2, bad2_msg = service_for("property_verify").run_action(
        other_verify_id, "核验产权", {"产权证号": "CL-DJ-2026-0099",
                                   "车辆识别代号": "LVSHCAMB4PE012345"})
    check(bad2 is None and "车辆" in bad2_msg, f"Test6: 车架号不符也不得核验 ({bad2_msg})")
    good, good_msg = service_for("property_verify").run_action(
        other_verify_id, "核验产权", {"产权证号": "CL-DJ-2026-0099",
                                   "车辆识别代号": "LVSHCAMB4PE099999"})
    check(good is not None and good["status"] == "已核验", f"Test6: 本案实际证明应通过 ({good_msg})")
    check(not flow.rows_for("contract", app8) or store6.find("contract", 9),
          "Test6: 两案合同分别归属本案")
    check(len(flow.rows_for("contract", other_app)) == 1, "Test6: 第二案应生成自己的合同")

    # ---------- 7. 未走完审批不能凭核验结果跳级 ----------
    print("=== Test 7: 未审批的抵押件不能跳级 ===")
    store7 = _reload_store()
    app_svc = service_for("application")
    pending_app, _ = app_svc.create_entry({
        "申请人": "冯十二", "身份证号": "APPL-0013", "贷款金额": 30.0,
        "备注说明": "尚未审批的车辆抵押", "案件编号": "CASE-0013",
        "抵押方式": "车辆抵押", "需产权核验": "是", "产权证号": "",
        "车辆识别代号": "LVSHCAMB4PE077777", "车辆登记证书号": "CL-DJ-2026-0077",
        "抵押登记人": "抵押登记人丁", "受理经办": "客户经理D",
    })
    appr, _ = service_for("approval").create_entry({
        "关联申请": f"申请#{pending_app['id']}-冯十二", "审批节点": "终审", "审批人员": "审批主管A"})
    appr["申请ID"] = pending_app["id"]
    appr["案件编号"] = "CASE-0013"
    check(appr["status"] == "草稿", "Test7: 新建审批应为草稿")
    verify_entry = flow.ensure_verification(pending_app)
    entry, msg = service_for("property_verify").run_action(
        verify_entry["id"], "核验产权", {"产权证号": "CL-DJ-2026-0077",
                                     "车辆识别代号": "LVSHCAMB4PE077777"})
    check(entry is not None and entry["status"] == "已核验", "Test7: 产权本身可以核验")
    check(appr["status"] == "草稿", f"Test7: 审批不得被核验结果改成已通过 (got {appr['status']})")
    check(not flow.rows_for("contract", pending_app), "Test7: 未审批完成不得发约")

    # ---------- 8. 案件视图能按案件编号查看同一份案件 ----------
    print("=== Test 8: 案件视图按案件编号查看 ===")
    store8 = _reload_store()
    case_view = __import__("app.routers.case_view", fromlist=["get_case"])
    service_for("approval").run_action(9, "审批通过")
    view = case_view.get_case("CASE-0008")
    check(view["申请ID"] == 8, f"Test8: 案件编号应定位到申请8 (got {view['申请ID']})")
    check(view["审批状态"] == "待补证", f"Test8: 另一处应看到待补证 (got {view['审批状态']})")
    check(view["收件待办"] is not None, "Test8: 案件视图应带出收件待办")
    check("客户经理A" in view["可领取人"], "Test8: 案件视图应显示可领取人")
    try:
        case_view.get_case("CASE-NOT-EXIST")
        check(False, "Test8: 不存在的案件应报 404")
    except Exception as exc:  # HTTPException
        check(getattr(exc, "status_code", None) == 404, f"Test8: 不存在案件应 404 (got {exc})")

    # ---------- 汇总 ----------
    print(f"\n{'='*50}")
    print(f"产权核验测试结果: {results['pass']} 通过, {results['fail']} 失败")
    if results["errors"]:
        for e in results["errors"]:
            print(f"  - {e}")
    return results


if __name__ == "__main__":
    results = _run_tests()
    sys.exit(1 if results["fail"] else 0)
