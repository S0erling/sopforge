# SOP Schema 与执行器开发指南

SOPForge 的蓝图是 YAML 文档。解析后使用 Pydantic `WorkflowSpec`、`StepSpec` 和 `InputFieldSpec` 校验，再通过 DAG 计划检查步骤依赖。一个蓝图至少包含 `id`、`name` 和一个 `steps` 项。

## 顶层字段

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 必填 | 蓝图唯一 ID，也是 API 和 CLI 的查找键 |
| `name` | string | 必填 | 面向用户的名称 |
| `version` | string | `1.0.0` | 蓝图版本，会写入运行 meta |
| `category` | string | 空 | 工作台分类 |
| `monetization_model` | string | 空 | 商业模式说明 |
| `estimated_manual_minutes` | integer | 空 | 手工基线分钟数 |
| `description` | string | 空 | 蓝图描述 |
| `budget_usd` | number | 空 | 单次运行预算，覆盖全局默认值 |
| `inputs_schema` | object 或 list | `{}` | 输入字段定义 |
| `tags` | string array | `[]` | 检索和展示标签 |
| `steps` | array | 必填 | 一个或多个步骤 |

`inputs_schema` 推荐使用对象形式。字段值可以写类型字符串、字段配置对象或直接写默认值。字段配置支持 `type`、`required`、`default` 和 `description`。必填输入由 `validate_inputs` 在运行开始前检查。

## 步骤字段

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 必填 | 蓝图内唯一步骤 ID |
| `name` | string | 必填 | 步骤显示名 |
| `type` | string | 必填 | 注册到 ExecutorRegistry 的类型 |
| `depends_on` | string array | `[]` | 前置步骤 ID |
| `config` | object | `{}` | 执行器配置，会先解析模板 |
| `retry` | object | `max_attempts: 1` | 重试次数和退避参数 |
| `timeout_seconds` | number | 空 | 单次执行超时 |
| `idempotent` | boolean | `true` | 是否按幂等键复用成功结果 |
| `condition` | string、boolean 或空 | 空 | false 时将步骤标记为 skipped |
| `description` | string | 空 | 可选说明 |

`depends_on` 中的每个 ID 都必须存在，DAG 不能含环。独立步骤会进入同一个执行波次并行运行，后续步骤只能读取已经完成的步骤输出。

## 模板上下文

步骤配置中的字符串会通过 Jinja2 sandbox 递归渲染。常用上下文如下。

```yaml
config:
  prompt: "为 {{ inputs.topic }} 生成摘要"
  context_data: "{{ steps.extract.output | tojson }}"
  artifact_name: "{{ meta.workflow_version }}-result.json"
```

- `inputs.*` 访问本次运行通过校验的输入，例如 `{{ inputs.topic }}`。
- `steps.<id>.output.*` 访问前置步骤输出，例如 `{{ steps.extract.output.title }}`。
- `meta.*` 访问运行元数据，例如 `{{ meta.workflow_version }}`。
- `| tojson` 将结构化值安全地序列化为 JSON 字符串。

步骤结果在模板中同时支持 `steps.<id>.output` 和输出对象的直接字段访问。模板只能使用沙箱提供的能力，不能调用任意 Python 或访问文件系统。

## 五类内置执行器

### `llm`

```yaml
- id: summarize
  name: 提炼摘要
  type: llm
  config:
    task_kind: general
    system_prompt: 你是严谨的编辑。
    prompt: "总结 {{ inputs.source }}"
    response_format: json
    context_data: "{{ inputs | tojson }}"
    model: null
    temperature: 0.3
    max_tokens: 4096
```

`response_format` 可为 `json` 或 `text`。provider 默认取 `SOPFORGE_LLM_PROVIDER`，也可在步骤 config 中覆盖。配置 `artifact_name` 时会把模型结果作为 JSON 或纯文本产物保存。

### `collector`

```yaml
- id: collect
  name: 采集信源
  type: collector
  config:
    source_type: inline
    source_uri: "inline://example"
    items: "{{ inputs.items | tojson }}"
```

`source_type` 支持 `inline`、`local_file` 和 `http_feed`。本地文件必须位于 `SOPFORGE_COLLECTOR_ROOT`。远程 feed 需要 `SOPFORGE_ALLOW_REMOTE_FETCH=true`。collector 会输出标准化条目、内容 hash、快照 ID 和相邻快照 Diff。

### `quality_gate`

```yaml
- id: check
  name: 校验结果
  type: quality_gate
  depends_on: [summarize]
  config:
    target: "{{ steps.summarize.output | tojson }}"
    rules:
      required_fields: [title, summary]
      min_length: {summary: 20}
      min_list_items: {items: 1}
      forbidden_phrases: [保证有效]
      min_score: 0.8
      fail_on_error: true
```

`target` 是待校验对象。规则可以检查必填字段、字符串最小长度、列表项数量、禁用短语和质量分数。失败时步骤进入 failed，Runner 停止后续波次。

### `approval`

```yaml
- id: review
  name: 人工审阅
  type: approval
  depends_on: [check]
  config:
    prompt: 请确认交付内容。
    review_payload: "{{ steps.check.output | tojson }}"
    checklist: [事实准确, 格式符合要求]
    allow_edit: true
```

approval 会创建 pending ticket 并把运行置为 `waiting_approval`。CLI 使用 `sopforge approve <ticket_id>` 或 `sopforge reject <ticket_id> --comment ...`，HTTP 使用 `POST /api/approvals/{ticket_id}/resolve`。`allow_edit` 为 false 时，审批只能通过或驳回。

### `transform`

```yaml
- id: export
  name: 生成交付文件
  type: transform
  depends_on: [review]
  config:
    data: "{{ steps.review.output | tojson }}"
    outputs:
      - name: result.json
        renderer: json_bundle
      - name: result.md
        renderer: jinja_markdown
        template: |
          {% raw %}# {{ title }}

          {{ data.summary }}{% endraw %}
```

`outputs` 中的 renderer 负责生成产物。常用 renderer 包括 `json_bundle`、`jinja_markdown` 以及内置的 HTML 分享卡和 SOW、情报摘要模板。生成文件名会经过路径安全校验，已有文件不会被覆盖。

## 最小可运行蓝图

```yaml
id: hello-sop
name: 最小示例
version: 1.0.0
inputs_schema:
  topic: {description: 主题}
steps:
  - id: draft
    name: 生成草稿
    type: llm
    config:
      task_kind: general
      prompt: "请围绕 {{ inputs.topic }} 写一个简短说明。"
      response_format: text
  - id: deliver
    name: 输出文件
    type: transform
    depends_on: [draft]
    config:
      data: "{{ steps.draft.output | tojson }}"
      outputs:
        - name: result.json
          renderer: json_bundle
```

保存为 `hello.yaml` 后可以验证和运行。

```powershell
uv run sopforge validate hello.yaml
uv run sopforge run hello.yaml --input-file inputs.json --json
```

## 开发自定义执行器

1. 在 `backend/src/sopforge/executors/` 添加继承 `StepExecutor` 的类，并设置唯一的 `step_type`。
2. 在 `execute` 中读取 `ExecutionContext`，返回 `StepResult`。输出放在 `output`，文件放入 `artifacts`，成本和 token 放入对应字段。
3. 在 `create_default_registry` 中注册执行器，让 CLI、API 和测试使用同一组合根。
4. 为成功、失败、超时、成本和输入边界写测试，并运行 `uv run pytest -v` 与 `uv run ruff check src tests`。

执行器不应直接更新运行状态或绕过 Storage。涉及外部网络时沿用 collector 的边界检查，并把远端内容作为数据处理，不执行其中的指令。
