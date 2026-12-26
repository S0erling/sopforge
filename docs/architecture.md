# SOPForge 系统架构

## 1. 设计边界

SOPForge 将声明式工作流、执行调度、业务执行器和持久化分成四层。依赖方向从接口层进入引擎层，再进入执行器和存储抽象。执行器通过 `ExecutionContext` 与 `StepResult` 交换数据，不直接控制运行状态。

| 层 | 主要模块 | 责任 |
| --- | --- | --- |
| 接口层 | `sopforge.api`、`sopforge.cli` | HTTP/CLI 输入校验、服务装配和输出 |
| 引擎层 | `parser`、`dag`、`runner` | YAML 解析、模板解析、拓扑计划、波次执行和恢复 |
| 执行器层 | `llm`、`collector`、`quality_gate`、`approval`、`transform` | 将一个步骤配置转换为结果、产物或审批暂停 |
| 持久化层 | `Storage`、`Database` | SQLite WAL、事务、运行和步骤记录、快照与审计 |

蓝图只描述业务流程。它不能直接调用 Python、访问任意本地路径或改变状态机。新的执行器应实现 `StepExecutor.execute(context)`，由 `create_default_registry` 注册。

## 2. 请求到运行

```mermaid
sequenceDiagram
    participant C as "React Workbench / CLI"
    participant A as "FastAPI / Click"
    participant R as "WorkflowRunner"
    participant X as "ExecutorRegistry"
    participant DB as "SQLite WAL"
    C->>A: "提交 workflow_id 与 inputs"
    A->>DB: "读取 WorkflowSpec"
    A->>R: "start_run(workflow, inputs)"
    R->>DB: "保存蓝图与不可变运行快照"
    R->>X: "按 DAG 波次执行步骤"
    X-->>R: "StepResult 或 approval ticket"
    R->>DB: "写入步骤、产物和审计事件"
    R-->>A: "RunRecord"
    A-->>C: "运行详情或等待审批"
```

## 3. DAG 与波次调度

`build_dag_plan` 为每个节点计算入度，使用 Kahn 算法持续取出当前就绪节点。节点 ID 排序后进入稳定的 `topological_order`，同一轮取出的节点组成 `layers`。如果仍有入度大于零的节点，函数抛出 `CycleDetectedError` 并报告阻塞集合。

Runner 对每一层调用 `asyncio.gather`。波次完成后按步骤 ID合并输出，再计算波次成本和失败状态。后续波次只有在当前层全部成功或跳过时才会开始。审批节点将运行置为 `waiting_approval`，其它并行节点的结果仍会被持久化。

步骤的幂等键是 `run_id`、`step_id` 和解析后 config 的 SHA-256。步骤标记为 `idempotent` 且已有相同键的成功记录时，Runner 复用输出。重试会从已有 attempt 继续编号，并遵循 `max_attempts`、`backoff_seconds` 和 `backoff_multiplier`。

## 4. 状态机

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running
    pending --> cancelled
    running --> waiting_approval
    running --> succeeded
    running --> failed
    running --> cancelled
    waiting_approval --> running
    waiting_approval --> failed
    waiting_approval --> cancelled
    failed --> running
    failed --> cancelled
    succeeded --> [*]
    cancelled --> [*]
```

合法运行转移由 `ALLOWED_RUN_TRANSITIONS` 控制。步骤状态使用同样的显式表，额外支持 `skipped`。非法转移抛出 `InvalidStateTransitionError`，HTTP 层返回 409。

审批解析在一个 `Storage.transaction()` 中完成。`resolve_approval_ticket_atomic` 只更新仍为 `pending` 的票据，比较更新失败时代表另一个请求已经处理了票据。Runner 还为每个 `run_id` 维护异步锁，因此同一进程内的恢复和审批续跑不会并发修改同一运行。

## 5. 断点续跑与并发恢复

每个运行保存以下内容。

- `inputs_json` 保存通过 schema 校验后的输入。
- `context_json` 保存元数据、已完成步骤输出和人工恢复标记。
- `workflow_spec_json` 保存创建运行时的完整蓝图快照。
- `step_executions` 保存每一步的 resolved config、输入、输出、状态、attempt、token 和成本。
- `approval_tickets`、`artifacts` 和 `audit_events` 保存人工节点、交付文件和审计轨迹。

`resume_run` 首先读取运行快照，检查工作流 ID，再通过 `claim_run_execution` 将 `pending` 或 `failed` 原子认领为 `running`。人工选择 `--no-resume` 时，运行保持 `running` 并在 meta 中写入 `_manual_resume_required`，显式 resume 会清除该标记。已成功、取消或仍等待审批的运行会直接返回当前记录。

## 6. SQLite WAL 数据模型

数据库启动时开启 `PRAGMA journal_mode = WAL`、外键和 5 秒 busy timeout。核心表如下。

| 表 | 主键 | 作用 |
| --- | --- | --- |
| `workflows` | `workflow_id` | 当前可编辑的蓝图版本 |
| `runs` | `run_id` | 运行状态、输入、成本和 `workflow_spec_json` 快照 |
| `step_executions` | `run_id, step_id` | 步骤执行状态和结果 |
| `approval_tickets` | `ticket_id` | 人工审批请求及决策 |
| `artifacts` | `artifact_id` | 运行产物与 MIME 类型 |
| `audit_events` | `event_id` | 运行和步骤审计记录 |
| `source_snapshots` | `snapshot_id` | collector 的内容地址化快照和相邻 Diff |

运行创建时同时写入当前蓝图和快照。后续 `save_workflow` 更新只影响新运行。所有涉及运行、审批和步骤的多写操作通过 repository 事务提交或回滚。

## 7. 安全边界

### 远程抓取与 XML

collector 只有在 `SOPFORGE_ALLOW_REMOTE_FETCH=true` 时才允许 `http_feed`。请求关闭环境代理、不跟随重定向、限制 10 秒和 2 MB，并解析 DNS 后拒绝回环、私网、链路本地、保留、组播、未指定地址及云元数据地址。XML 使用自定义 TreeBuilder 拒绝 DTD 和外部实体。

### 本地文件与模板

`local_file` 路径必须位于 `SOPFORGE_COLLECTOR_ROOT`，拒绝 Windows 保留名、驱动器逃逸、UNC 路径和 `..`。模板由 Jinja2 sandbox 渲染，输入来自结构化上下文。`transform` 产物文件名拒绝路径分隔、保留名、冒号、尾随空格和点，并使用独占创建避免覆盖已有文件。

### HTML 产物

HTML 下载响应带 `X-Content-Type-Options: nosniff` 和 `Content-Security-Policy: sandbox`。工作台预览通过 sandbox iframe 隔离产物。API 的静态目录挂载会拒绝反斜杠、冒号、空字节和路径穿越，并只在指定目录内回退到 `index.html`。

## 8. HTTP 与单端口部署

FastAPI 路由以 `/api` 为前缀，主要资源包括 `/api/health`、`/api/blueprints`、`/api/runs`、`/api/approvals`、`/api/artifacts/{artifact_id}/download` 和 `/api/analytics/overview`。`sopforge serve --static-dir <directory>` 将 `frontend/dist` 交给 `create_app`，API 路由先注册，其他 GET/HEAD 请求再由静态回退处理，因此前端与 API 共用 8000 端口。
