# 信贷审批协作台

客户经理、风控专员和审批主管协同受理贷款申请、执行风险评估、多层审批放款并跟踪贷后管理。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 贷款申请 | `application` | 申请单 | 申请人、身份证号、贷款金额 |
| 风险评估 | `risk_assess` | 评估单 | 关联申请、信用评分、收入负债比 |
| 审批流程 | `approval` | 审批单 | 关联申请、审批节点、审批人员 |
| 合同签订 | `contract` | 合同 | 关联申请、合同编号、借款金额 |
| 放款管理 | `disburse` | 放款单 | 关联合同、放款金额、收款账户 |
| 还款记录 | `repayment` | 还款记录 | 关联合同、应还日期、应还金额 |
| 催收管理 | `collection` | 催收单 | 关联合同、逾期金额、逾期天数 |
| 抵押物管理 | `collateral` | 抵押物 | 关联申请、抵押物类型、评估价值 |
| 收件待办 | `document_intake` | 收件待办 | 关联申请、可领取人、领取人、收件状态 |
| 产权核验 | `property_verify` | 产权核验 | 关联申请、产权证号、车辆识别代号、核验结果 |
| 客户档案 | `customer_profile` | 客户 | 客户姓名、身份证号、联系电话 |
| 授信额度 | `credit_line` | 额度单 | 关联客户、授信金额、已用额度 |
| 贷后检查 | `review_report` | 检查单 | 关联合同、检查类型、检查结论 |
| 费用管理 | `fee_mgmt` | 费用单 | 关联合同、费用类型、费用金额 |
| 担保管理 | `guarantee` | 担保单 | 关联申请、担保人、担保方式 |
| 渠道管理 | `channel_mgmt` | 渠道单 | 渠道名称、合作类型、引流数量 |
| 产品配置 | `product` | 产品单 | 产品名称、利率区间、期限范围 |
| 提前还款 | `early_settle` | 提前还款单 | 关联合同、剩余本金、申请日期 |
| 罚息管理 | `overdue_penalty` | 罚息单 | 关联合同、逾期本金、罚息天数 |
| 黑名单管理 | `blacklist` | 黑名单 | 人员姓名、身份证号、列入原因 |
| 报表统计 | `report` | 报表 | 报表名称、统计周期、放款总额 |
| 内审稽核 | `internal_audit` | 审计单 | 审计范围、审计日期、抽样笔数 |

## 产权核验与发约

需要抵押的贷款必须取得**本案有效**的产权核验结果才能发约，流程如下：

1. 审批主管执行「审批通过」：
   - 需要产权核验但缺证明 → 审批单转为 `待补证`，写入「缺证原因」「发约失败原因」，
     不生成合同；同时生成 `待补` 抵押物、`待核验` 产权核验和 `待领取` 收件待办。
   - 已确认按无抵押产品承做（`抵押方式` 含“无抵押/信用”等）→ 照常通过并发约，
     不因缺产权号阻断。
2. 客户带材料到窗口：收件待办的 `抵押登记人` 或 `原受理经办` 任一方都可用
   「领取收件」动作领取；其他人员会被拒绝。只收到押品照片时不能登记收件。
3. 抵押经办在「产权核验」执行「核验产权」，需提供产权证号和车辆识别代号：
   - 证号必须等于申请上的 `车辆登记证书号`，车架号必须等于本案 `车辆识别代号`，
     且不能与其他申请已核验的证明重复，否则核验不通过。
   - 核验通过后把确权结论回写原审批待办，审批状态变为 `已通过`，
     并由审批同步开放发约（生成合同）。空草稿或错误的核验记录不能替代产权证明。
   - 原审批还没走完的案件，核验结果只记录、不回写审批，避免缺证明跳级。
4. 审批生成合同后，原有「审核合同 → 还款计划」数据流保持不变。

动作接口支持带参数：`POST /api/<module>/<id>/actions`
请求体 `{"action": "核验产权", "values": {"产权证号": "...", "车辆识别代号": "..."}}`。


- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 本次新增测试：`backend/tests/test_property_workflow.py`（缺证、无抵押、领取权限、
  跨案借用、回写发约、跳级防护）。
