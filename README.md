<div align="center">
  <img src="assets/icon.svg" width="64" height="64" alt="SOPForge">
  <h1>SOPForge</h1>
  <p>把可复用的赚钱与业务 SOP 编排成自动化流水线，关键节点由人审批和微调，最后自动导出可以直接交付的成品。</p>
  <p>
    <a href="https://www.python.org/downloads/release/python-3120/"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12"></a>
    <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white" alt="FastAPI"></a>
    <a href="https://react.dev/"><img src="https://img.shields.io/badge/React-18.3.1-61DAFB?logo=react&logoColor=20232A" alt="React 18.3.1"></a>
    <a href="https://www.typescriptlang.org/"><img src="https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white" alt="TypeScript"></a>
    <a href="https://www.sqlite.org/wal.html"><img src="https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white" alt="SQLite WAL"></a>
    <img src="https://img.shields.io/badge/Tests-141%20Passing-2E7D32" alt="141 tests passing">
  </p>
</div>

<p align="center">
  <a href="#核心理念">核心理念</a> ·
  <a href="#3-套变现蓝图">3 套变现蓝图</a> ·
  <a href="#3-步快速体验">3 步快速体验</a> ·
  <a href="#接入真实大模型">接入真实大模型</a> ·
  <a href="#架构与工程亮点">架构与工程亮点</a> ·
  <a href="#延伸文档">延伸文档</a>
</p>

## 核心理念

SOPForge 面向独立开发者、小型工作室和需要重复交付业务服务的团队。你可以把一套业务流程写成 YAML 蓝图，SOPForge 会把它转换为有依赖关系的工作流并持久化每一步的结果。

它的工作方式很直接。

- AI 处理约 80% 的重复步骤，例如整理素材、起草内容、分析信号和拆分报价。
- 质量门禁在交付前检查必填字段、最小长度、列表数量和禁止表述。
- 人工审批卡点把业务判断留给人。审批者可以在线修改正文、报价或其他 payload，再决定是否继续。
- 审批通过后自动生成 Markdown、HTML 卡片或 SOW 提案书，同时保留 JSON 数据包。

```mermaid
flowchart LR
    A["输入素材 / 业务需求"] --> B["AI 执行重复步骤"]
    B --> C["质量门禁检查"]
    C --> D["人工审批卡点（可改稿 / 改价）"]
    D --> E["自动导出 Markdown / HTML / SOW 成品"]
```

## 3 套变现蓝图

三套蓝图都可以在没有 API Key 的离线 Mock 模式下完整运行。表中的节省时间来自蓝图的 `estimated_manual_minutes` 字段，仅作人工基线参考，不作收入承诺。

| 蓝图 ID | 适合谁 | 解决什么痛点 | 人工把关什么 | 产出文件 | 预估节省工时 |
| --- | --- | --- | --- | --- | ---: |
| `content-repurposing-sop` | 内容代运营者、品牌内容团队 | 一份访谈或复盘要改写成多个平台版本 | 事实与原始材料一致、品牌口径、导流方式、画面和口播可执行 | `distribution.md`、`distribution.html`、`distribution.json` | 150 分钟/次 |
| `competitor-intel-digest-sop` | 行业研究员、选品顾问、产品团队 | 竞品信息分散，周报容易混淆事实与判断 | 快照差异数量、结论出处、验证动作是否可执行 | `digest.md`、`digest.html`、`digest.json` | 120 分钟/次 |
| `freelance-proposal-sop` | 独立开发者、技术咨询顾问 | 客户需求难拆分，报价与验收边界容易失控 | 预算与周期、里程碑验收、付款节点、变更流程 | `proposal.md`、`proposal.html`、`proposal.json` | 180 分钟/次 |

<details>
<summary><strong>一稿四发 · 内容分发包</strong>（<code>content-repurposing-sop</code>）</summary>

**输入示例**

- `topic`：社区烘焙店的晚间预售
- `source_text`：包含盘点、预售、剩余量和试验结果的原始复盘
- `audience`：社区门店店主
- `cta`：希望读者参与讨论的行动建议

**自动跑哪些步骤**

1. 提取主题、受众、事实要点和 CTA。
2. 并行起草公众号文章、小红书笔记、短视频分镜与口播、社交平台串文。
3. 检查四个平台的必填字段、正文长度、标签数量、分镜数量和宣传表述。

**人工审批改什么**

在“品牌方审稿”卡点检查数据是否来自原始材料、品牌口径和导流方式是否合规，也可以直接修订正文或添加 `editor_note`。

**导出什么成品**

`distribution.md` 是合并后的分发包，`distribution.html` 是分享卡片，`distribution.json` 保存结构化数据。

</details>

<details>
<summary><strong>行业竞品与选品周报</strong>（<code>competitor-intel-digest-sop</code>）</summary>

**输入示例**

- `industry`：跨境电商库存管理
- `audience`：正在选择多仓工具的出海品牌运营负责人
- `source_type`：`inline`、`local_file` 或 `http_feed`
- `source_uri` 与 `items`：信源标识和带稳定 `id` 或 `url` 的条目数组

**自动跑哪些步骤**

1. 采集并规范化信源条目，与上一次同一信源快照做新增、变更、移除和未变对比。
2. 区分事实、判断和验证动作，生成机会分析。
3. 检查标题、摘要、变化描述、移除条目和机会列表是否完整，并拦截夸大表述。

**人工审批改什么**

在“主编核稿”卡点核对上期对比数量、结论出处和验证动作，可以修订分析并添加 `editor_note`。

**导出什么成品**

`digest.md` 是订阅周报，`digest.html` 是情报 HTML 卡片，`digest.json` 是结构化数据包。

</details>

<details>
<summary><strong>技术咨询报价与工作说明书</strong>（<code>freelance-proposal-sop</code>）</summary>

**输入示例**

- `client_name`：澄岸家居供应链有限公司
- `project_name`：经销商订单对账门户
- `brief`：按可验收业务需求分段提供的项目说明
- `budget_cny`：42000
- `timeline_weeks`：4
- `daily_rate_cny`：2600，可选，默认值为 2400

**自动跑哪些步骤**

1. 澄清需求、约束、范围、假设和排除项。
2. 拆分至少三个工作包，计算人日、金额、总价、付款条款和变更政策。
3. 用质量门禁校验报价不超过预算、工期不超过周期，且总价等于人日乘日费率。

**人工审批改什么**

在“确认报价及合同边界”卡点检查预算、周期、里程碑验收、付款节点和变更流程，必要时修改交付文本或添加 `editor_note`。

**导出什么成品**

`proposal.md` 是工作说明书，`proposal.html` 是提案页面，`proposal.json` 保存报价与范围数据。

</details>

## 3 步快速体验

> **无需配置任何 API Key。** 内置确定性、高保真 Mock 模式，使用样例输入即可在本地跑通从执行、审批到导出的全流程。

### 方式 A · 一键打开 Web 可视化工作台

先准备 Python 3.12、[`uv`](https://docs.astral.sh/uv/)、Node.js 和 npm。首次安装依赖可以执行以下命令。

```powershell
cd backend
uv sync
cd ..\frontend
npm.cmd install
cd ..
```

1. 在仓库根目录运行启动脚本。

   ```powershell
   .\scripts\serve.ps1
   ```

   脚本会构建前端，并启动单端口 FastAPI 服务。也可以手动执行。

   ```powershell
   cd frontend
   npm.cmd run build
   cd ..\backend
   uv run sopforge serve --static-dir ..\frontend\dist
   ```

2. 浏览器打开 `http://127.0.0.1:8000`，进入蓝图列表，选择任意内置蓝图并使用样例输入运行。
3. 在运行详情中查看分层 DAG，打开待审批任务，在右侧审批抽屉中修改 payload 或添加审核意见，批准后查看并预览 HTML 产物。

### 方式 B · 前后端热重载开发模式

```powershell
.\scripts\dev.ps1
```

后端 API 使用 `http://127.0.0.1:8000`，前端 Vite 使用 `http://127.0.0.1:5173`。Vite 会把 `/api` 请求代理到后端。脚本会同时启动两个进程，按 `Ctrl+C` 结束。

### 方式 C · 命令行完整闭环体验

在 `backend` 目录执行。每一步的输出中都会显示运行 ID 或审批单 ID，下一条命令将占位符替换为实际值。

```powershell
cd backend

# 1. 查看三套内置蓝图
uv run sopforge list

# 2. 使用内置样例启动内容分发蓝图，运行会在人工审批处暂停
uv run sopforge run content-repurposing-sop --use-sample

# 3. 列出待审批单，记下 ticket_id
uv run sopforge approvals

# 4. 通过审批，默认自动续跑到导出步骤
uv run sopforge approve <ticket-id> --comment "检查通过"

# 5. 使用上一步输出的 run_id 导出交付文件
uv run sopforge export-artifacts <run-id> --output-dir artifacts\<run-id>
```

如果需要在通过前修改审批数据，可以先把完整 JSON 或 YAML 写入文件，再执行 `approve <ticket-id> --edit-file review.json`。`approve` 默认会自动续跑，使用 `--no-resume` 时需要再执行 `uv run sopforge resume <run-id>`。

## 接入真实大模型

默认值是 `SOPFORGE_LLM_PROVIDER=mock`。真实模型只在需要时配置环境变量。四种模式使用同一套工作流和审批流程。

| 模式 | `SOPFORGE_LLM_PROVIDER` | 需要配置的环境变量 |
| --- | --- | --- |
| 离线 Mock | `mock` | 无需 API Key。可保留 `SOPFORGE_LLM_PROVIDER=mock` |
| OpenAI | `openai` | `SOPFORGE_OPENAI_API_KEY`、`SOPFORGE_OPENAI_BASE_URL`、`SOPFORGE_OPENAI_MODEL` |
| DeepSeek / OpenRouter 兼容接口 | `openai_compatible` | `SOPFORGE_OPENAI_API_KEY`、`SOPFORGE_OPENAI_BASE_URL`、`SOPFORGE_OPENAI_MODEL` |
| Anthropic | `anthropic` | `SOPFORGE_ANTHROPIC_API_KEY`、`SOPFORGE_ANTHROPIC_MODEL` |

DeepSeek 可以把 `SOPFORGE_OPENAI_BASE_URL` 设为 `https://api.deepseek.com/v1`，OpenRouter 可以设为 `https://openrouter.ai/api/v1`。OpenAI 默认地址是 `https://api.openai.com/v1`。模型名由对应服务商决定。

最小配置示例可以从 [`.env.example`](.env.example) 复制。下面只展示 OpenAI-compatible 接口的形式。

```dotenv
SOPFORGE_LLM_PROVIDER=openai_compatible
SOPFORGE_OPENAI_API_KEY=替换为你的密钥
SOPFORGE_OPENAI_BASE_URL=https://api.deepseek.com/v1
SOPFORGE_OPENAI_MODEL=替换为服务商支持的模型名
```

Anthropic 原生 Messages API 使用以下变量。

```dotenv
SOPFORGE_LLM_PROVIDER=anthropic
SOPFORGE_ANTHROPIC_API_KEY=替换为你的密钥
SOPFORGE_ANTHROPIC_MODEL=替换为服务商支持的模型名
```

其余运行控制项也在 [`.env.example`](.env.example) 中，包括数据库路径、默认预算、是否允许公开 HTTP(S) feed、collector 根目录和显式 CORS 来源。

## 架构与工程亮点

### 分层架构

```mermaid
flowchart TD
    A["React + TypeScript 工作台 / Click CLI"] --> B["FastAPI API 层"]
    B --> C["Workflow Runner 状态机"]
    C --> D["DAG 计划器"]
    D --> E["Executor Registry"]
    E --> F["LLM / Collector / Quality Gate / Approval / Transform"]
    C --> G["SQLite WAL 持久化"]
    F --> G
    C --> H["不可变 workflow snapshot"]
    G --> I["运行详情 / 审批队列 / 交付产物"]
```

### 工程能力速览

| 领域 | 实现要点 |
| --- | --- |
| DAG 调度 | 使用确定性的 Kahn 拓扑算法。节点和边按 ID 排序，输出稳定的拓扑序与执行波次，检测依赖环并返回被阻塞节点。 |
| 波次并行 | 同一波次中互不依赖的步骤并行执行，结果按步骤 ID 稳定合并，避免把可并行的重复工作串行化。 |
| 运行一致性 | 启动运行时保存输入、预算、上下文与完整 `workflow_spec_json`。后续编辑同名蓝图不会改变已经开始的运行。 |
| 并发与审批 | 运行级 claim 锁限制恢复竞争，SQLite 连接锁和事务边界保证状态变更原子提交。审批 payload 可编辑，审批通过后可自动续跑。 |
| 成本控制 | 每步记录 token、成本、尝试次数和状态。运行成本超过 `budget_usd` 时停止后续执行，蓝图预算可以覆盖默认预算。 |
| 外部输入 | 远程抓取默认关闭。开启后检查 URL 解析地址，阻止私网、回环、链路本地、保留地址和云元数据地址，并限制大小与重定向。 |
| XML 与路径 | XML 解析拒绝 DTD 和外部实体。local file 受 collector 根目录约束，导出文件名限制在目标目录内。 |
| 产物预览 | HTML 产物响应带 `Content-Security-Policy: sandbox`，前端预览使用 `<iframe sandbox>`，降低产物中脚本和外部内容的影响面。 |
| 前端体验 | React + TypeScript + Vite + Tailwind CSS + Lucide。工作台包含浅色/深色切换、交互式 SVG DAG、审批编辑抽屉和 HTML 产物沙箱预览。 |

<details>
<summary><strong>项目结构</strong></summary>

```text
.
├── assets/icon.svg
├── backend/
│   ├── src/sopforge/
│   │   ├── api/                 # FastAPI 应用、路由和 HTTP schema
│   │   ├── blueprints/          # 三套内置 YAML 蓝图
│   │   ├── domain/              # 模型、错误和状态机
│   │   ├── engine/              # YAML 解析、DAG 计划和 Runner
│   │   ├── executors/           # LLM、collector、quality、approval、transform
│   │   ├── storage/             # SQLite schema 与 repository
│   │   └── cli.py               # Click 命令
│   └── tests/                   # 后端自动化测试
├── docs/                        # 架构、变现手册和 SOP Schema
├── frontend/
│   ├── src/                     # React 工作台
│   └── package.json
├── scripts/dev.ps1
├── scripts/serve.ps1
└── .env.example
```

</details>

## 自动化测试与验收

后端当前有 126 项 Pytest，通过 Ruff 检查且零告警。前端当前有 15 项 Vitest，并通过 TypeScript 检查与 Vite 构建。

```powershell
# 后端
cd backend
uv run pytest -v
uv run ruff check src tests

# 前端
cd ..\frontend
npm.cmd test
npm.cmd run typecheck
npm.cmd run build
```

后端测试覆盖单元、DAG、引擎、并发、SSRF、XXE、XSS、三套蓝图 E2E、CLI 和 HTTP 集成。前端测试覆盖工作台、审批抽屉、HTML 产物沙箱预览和 DAG 画布等关键交互。

## 延伸文档

| 文档 | 内容 |
| --- | --- |
| [系统架构](docs/architecture.md) | 分层边界、状态机、调度、持久化和安全边界。 |
| [变现实战手册](docs/monetization-playbooks.md) | 三套蓝图对应的服务模式、交付方式和使用建议。 |
| [SOP Schema 规范](docs/sop-schema.md) | YAML 字段、模板表达式和自定义执行器。 |

---

SOPForge 使用 Python 3.12、`uv`、FastAPI、Pydantic v2、Click、SQLite WAL、React、TypeScript、Vite、Tailwind CSS、Lucide 和 Vitest 构建。
