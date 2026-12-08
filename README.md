# AI 智能合同审查台

AI 识别合同条款并标注风险点，支持人工复核与审查批次管理。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 合同登记 | `contract` | 合同登记 | 合同名称、签署方、签署日期 |
| 条款字典 | `clause_dict` | 条款字典 | 条款类别、判定说明、风险等级 |
| 风险标注 | `risk_label` | 风险标注 | 风险类别、标注依据、涉及条款 |
| 审查记录 | `review_log` | 审查记录 | 审查编号、审查人员、审查日期 |
| 审查批次 | `review_batch` | 审查批次 | 批次编号、进入日期、合同范围 |
| 审查规则 | `rule_dict` | 审查规则 | 规则名称、适用类别、生效日期 |
| 比对报告 | `compare_report` | 比对报告 | 原合同号、新合同号、差异摘要 |
| 签署人审核 | `signer_audit` | 签署人审核 | 签署人名称、审核结果、审核日期 |
| 法规库维护 | `law_library` | 法规库维护 | 法规编号、生效日期、适用范围 |
| 合规检查 | `compliance` | 合规检查 | 检查项名称、合规结果、检查日期 |
| 审查统计 | `review_stats` | 审查统计 | 统计周期、风险分布、审查通过 |
| 修订建议 | `revision` | 修订建议 | 建议编号、涉及条款、修订内容 |
| 归档管理 | `archive` | 归档管理 | 归档编号、归档日期、合同范围 |
| 通知模板 | `notify_tmpl` | 通知模板 | 模板名称、通知类型、触发条件 |
| 访问控制 | `access_ctrl1` | 访问控制 | 角色名称、模块范围、数据边界 |
| 操作日志 | `audit_log` | 操作日志 | 操作用户、操作模块、操作时间 |
| 规则版本 | `rule_ver` | 规则版本 | 版本编号、生效日期、变更说明 |
| 版本发布 | `release_mgmt` | 版本发布 | 发布说明、审核人员、回退版本 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。

## 比对报告：可签收差异摘录与修订迁入

比对报告模块新增了“差异摘录签收”入口：比对报告列表页右上角的 **差异摘录签收入口**、每行的 **差异摘录定位**，以及左侧导航 **差异摘录签收**（路由 `/diff-desk`）都进入专用工作台。

- **无害增删标记**：报告的 `差异摘要` 与每条差异摘录使用纯文本记号
  `〔删〕被删文字〔/删〕`、`〔增〕新增文字〔/增〕` 保存（中文数量短语按整词对齐，如 `三日→五日` 标记为
  `〔删〕三日〔/删〕〔增〕五日〔/增〕`）。记号不是 HTML，列表用文本插值原样显示；
  合同原文里的尖括号（`<合同>`）、实体（`&amp;`）、普通标签示例（`<p>`）始终只作为文字。
  列表文字、复制结果（含剪贴板）与 CSV 导出（`/api/compare_report/export`、
  `/api/diff-workflow/excerpts/export.csv`）是同一段文字、同一顺序。
- **圈选发起修订**：在预览中用鼠标圈选第二处“三日”（也可点击红色删除标记），填写接单人后发起修订单。
  申请随单冻结圈选时的整版段落快照；接单人可直接打开“当时圈到的原段”，也可选择当前版本严格核验。
  定位按“段落身份 + 段内出现序号”匹配；移位（第二段移到第一段）可按全文一致对应；
  找不到同一处时进入 `待核` 并列出同文候选，**不会跳到其它同文片段**。
- **受理规则**：同一报告同一段落在途申请只受理一次（重复提交返回 `ok:false`），不同段落可各有一笔。
- **签收与迁入**：核准人（甲）可签收原报告摘录并生成必须由经办人（乙）完成的迁入件；
  也可当场转交乙，由乙在新版上重验选区、执行迁入并直接签发。两张资格（甲的原摘录签收、
  乙的迁入执行）指向同一笔未执行修订。新版删除第一段、第二段移位后，乙的重验会定位到新位置。
- **发布门槛**：发布单按目标新版核验迁入件；只有旧摘录签收而没有现行段落重验/迁入时，
  “用该新版尝试发布”保持 `待核` 且不写签发人。核验通过后发布单记录
  **签发人（路径 A 为甲、路径 B 为乙）、待办人（乙）、最终改动位置（移位后第 1 段 `三日→五日`）**。

工作流接口前缀 `/api/diff-workflow`（`GET /state` 汇总；`POST /reports` 生成报告；
`POST /excerpts/{id}/sign` 签收；`POST /applications` 发起修订；
`POST /applications/{id}/accept|verify-current|transfer|migrations`；
`POST /migrations/{id}/reverify|apply|issue`；
`POST /publish-orders` 与 `POST /publish-orders/{id}/publish`）。
工作台右上角“载入‘两段三日’示例”可一键生成含尖括号/实体/标签文字的两段 `三日` 对照样例。

