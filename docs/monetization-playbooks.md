# SOPForge 变现实战手册

这三套蓝图适合个人顾问、小型内容工作室和有明确交付边界的服务团队。它们减少重复整理和格式化时间，人工仍然负责事实核对、客户口径和最终承诺。

## 玩法一：内容矩阵与内容复利代运营

蓝图 ID 是 `content-repurposing-sop`。输入一份访谈、复盘或业务素材，流程提炼事实，再并行生成公众号、小红书、短视频分镜和社交串文。`quality_check` 检查字段、最小长度、列表数量和夸大表达，`human_review` 让品牌方在交付前修改正文。

### 适合的服务形态

- 为本地门店、培训机构或 B2B 创业公司做月度内容包。
- 把一次访谈整理为一周或两周的内容矩阵。
- 将 SOPForge 作为内部生产台，人工负责采访、选题判断、审稿和发布。

### 获客和交付

先用客户公开的一篇文章或一次业务复盘做小样。展示一份事实提取表、四种渠道的差异和一张人工修改清单。正式交付时要求客户提供原始素材、目标受众、品牌禁用表述和 CTA。交付物是 `distribution.md`、`distribution.html` 和 `distribution.json`，分别适合审阅、分享和继续加工。

### 质量卡点

人工审稿必须检查数字、时间、适用范围和案例因果关系。短视频分镜要由真实拍摄条件复核，标签要符合平台规则，CTA 要与客户实际承接能力一致。不要把蓝图的禁止词检查当作事实审查的替代品。

### 参考定价与时间 ROI

蓝图字段给出的手工基线是 150 分钟/次。可以按选题包收费，例如将固定月费拆成素材整理、四平台初稿、审稿修改和发布支持四项。定价时先记录真实人工时间，再将节省出的时间用于采访和客户沟通。若一次内容包实际需要 45 分钟人工复核，剩余时间才是可用于提高毛利或增加服务频次的空间。

## 玩法二：付费行业周报与 B2B 竞品监测

蓝图 ID 是 `competitor-intel-digest-sop`。`collector` 支持 `inline`、`local_file` 和受开关控制的 `http_feed`。每次采集都会保存 `source_snapshots`，按稳定 ID 计算新增、移除、变更和未变化数量，再交给分析节点生成带证据和验证动作的周报。

### 配置信源

验证阶段使用 `inline` 条目或本地文件。稳定运行时可以让外部调度器定期调用 API `POST /api/runs`，输入 `workflow_id`、`source_type`、`source_uri` 和 `items`。接入 RSS 或 Atom 前需要明确开启 `SOPFORGE_ALLOW_REMOTE_FETCH=true`，并确认地址属于允许抓取的公开来源。执行结果中的 `snapshot_id` 和 `previous_snapshot_id` 可用于审计两期之间的变化。

### 降低信息噪音

不要把整份抓取内容直接交给客户。先用 Diff 筛选新增和变更，再由人工核对原始链接、发布日期和上下文。`quality_check` 只保证结构和最小内容，主编仍需区分事实、判断和待验证动作。每条机会至少保留 `source`、`url`、`evidence`、`action` 和 `risk`。

### 交付形态

可以按固定行业、固定频率和固定收件人售卖订阅周报，也可以为一个 B2B 客户做竞争对手监测外包。`digest.md` 适合邮件或知识库，`digest.html` 适合直接分享，`digest.json` 适合客户内部系统二次使用。客户应知道哪些结论是公开信源事实，哪些是研究判断。

## 玩法三：提高外包与技术咨询成单率

蓝图 ID 是 `freelance-proposal-sop`。输入客户名称、项目名称、需求、预算、周期和日费率，流程先筛选范围，再拆分工作包，计算报价，最后在 `pricing_guardrail` 中校验总价、人日、日费率、周期和预算上限。

### 需求筛选

把 brief 按可验收业务流程分段输入。先看是否有明确的用户、数据来源、权限、验收人和上线边界。`qualify_lead` 会把缺失信息整理进 `assumptions`，把不应承诺的内容放入 `exclusions`。报价前人工确认这些字段，避免把不清晰的需求转成固定价格风险。

### 三档报价策略

可以在蓝图外部准备基础、标准和扩展三档工作范围，每档使用不同的日数和验收项。每档都必须满足 `quote_cny == total_days * daily_rate_cny`，工作包金额必须相加等于总价。三档的差异应来自交付范围、周期和支持方式，不应靠模糊承诺或无限修改吸引签约。

### SOW 交付

客户确认后导出 `proposal.html`、`proposal.md` 和 `proposal.json`。HTML 适合展示，Markdown 适合版本管理，JSON 适合写入 CRM 或合同生成流程。人工要复核每个工作包是否可单独验收，付款节点是否对应里程碑，变更流程是否说明重新估算和延期条件。

## 真实 LLM 接入与成本控制

开发和演示阶段使用 `SOPFORGE_LLM_PROVIDER=mock`。生产接入 OpenAI-compatible 服务时设置 `SOPFORGE_OPENAI_API_KEY`、`SOPFORGE_OPENAI_BASE_URL` 和 `SOPFORGE_OPENAI_MODEL`。DeepSeek 与 OpenRouter 使用相同字段，Anthropic 则使用对应的 API key 和 model 字段。

建议先为每套蓝图设置合理的 `budget_usd`，再用 `SOPFORGE_DEFAULT_BUDGET_USD` 作为兜底。通过运行记录观察 token 和成本，限制 `max_tokens`，复用已成功的幂等步骤，并让人工审批尽早出现在高风险或高成本节点之后。不要把自动生成内容直接视为可发布结论，保留信源、输入和审计事件，才能解释交付结果。
