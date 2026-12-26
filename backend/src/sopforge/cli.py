"""Click commands for local SOPForge runs, review and delivery."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from functools import cached_property
from pathlib import Path, PureWindowsPath
from typing import Any

import click
import yaml

from sopforge.blueprints import get_builtin_blueprint, get_sample_inputs, load_builtin_blueprints
from sopforge.config import Settings
from sopforge.domain.errors import ResourceNotFoundError, SOPForgeError, WorkflowValidationError
from sopforge.domain.models import RunRecord, RunStatus, WorkflowSpec
from sopforge.engine import WorkflowRunner, build_dag_plan, parse_workflow_yaml
from sopforge.executors import HumanApprovalExecutor, create_default_registry
from sopforge.storage import Storage

_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)
_DIRECTORY = click.Path(file_okay=False, path_type=Path)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def _read_data(path: Path) -> Any:
    text = path.read_text(encoding="utf-8-sig")
    return yaml.safe_load(text) if path.suffix.lower() in {".yaml", ".yml"} else json.loads(text)


class _App:
    def __init__(self, settings: Settings, as_json: bool) -> None:
        self.settings = settings
        self.as_json = as_json

    @cached_property
    def storage(self) -> Storage:
        storage = Storage(self.settings.db_path)
        click.get_current_context().call_on_close(storage.close)
        return storage

    @cached_property
    def runner(self) -> WorkflowRunner:
        registry = create_default_registry(self.storage, self.settings)
        return WorkflowRunner(self.storage, registry, self.settings)

    def emit(self, value: Any, human: str) -> None:
        click.echo(_json(value) if self.as_json else human)

    def show_run(self, run: RunRecord, *, fail_on_error: bool = True) -> None:
        record = run.model_dump(mode="json", exclude={"inputs", "context"})
        steps = self.storage.list_step_executions(run.run_id)
        tickets = self.storage.list_approval_tickets(run.run_id, pending_only=True)
        record["steps"] = [
            step.model_dump(mode="json", exclude={"input", "output", "resolved_config"})
            for step in steps
        ]
        record["pending_approvals"] = [t.ticket_id for t in tickets]
        record["artifacts"] = [a.name for a in self.storage.list_artifacts(run.run_id)]
        lines = [f"{run.workflow_id}  {run.run_id}  {run.status}  ${run.total_cost_usd:.6f}"]
        lines.extend(f"  {s.step_id}  {s.status}" for s in steps)
        lines.extend(f"待审批 {t.ticket_id}\n{t.prompt}" for t in tickets)
        lines.extend(record["artifacts"])
        if run.error:
            lines.append(run.error)
        self.emit(record, "\n".join(lines))
        if fail_on_error and run.status == RunStatus.FAILED:
            raise click.exceptions.Exit(1)

    def workflow(self, value: str) -> WorkflowSpec:
        if Path(value).is_file():
            return parse_workflow_yaml(Path(value).read_text(encoding="utf-8-sig"))
        try:
            return self.storage.get_workflow(value)
        except ResourceNotFoundError:
            return get_builtin_blueprint(value)


class _Group(click.Group):
    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except (SOPForgeError, OSError, ValueError, sqlite3.Error, yaml.YAMLError) as exc:
            if ctx.obj and ctx.obj.as_json:
                click.echo(_json({"error": str(exc)}))
                raise click.exceptions.Exit(1) from exc
            raise click.ClickException(str(exc)) from exc


@click.group(cls=_Group)
@click.option("--db", type=click.Path(dir_okay=False), help="SQLite 数据库路径。")
@click.option("--json", "as_json", is_flag=True, help="输出 JSON。")
@click.pass_context
def cli(ctx: click.Context, db: str | None, as_json: bool) -> None:
    """管理 SOP 蓝图、工作流运行、审批与交付文件。"""
    settings = Settings(**({"db_path": db} if db else {}))
    ctx.obj = _App(settings, as_json)


@cli.command("list")
@click.pass_obj
def list_workflows(app: _App) -> None:
    """列出内置蓝图和数据库中的工作流。"""
    workflows = {w.id: w for w in load_builtin_blueprints()}
    workflows.update({w.id: w for w in app.storage.list_workflows()})
    rows = [
        w.model_dump(mode="json", exclude={"steps", "inputs_schema"}) for w in workflows.values()
    ]
    app.emit(rows, "\n".join(f"{w.id}  {w.name}  {w.category or ''}" for w in workflows.values()))


@cli.command()
@click.argument("yaml_file", type=_FILE)
@click.pass_obj
def validate(app: _App, yaml_file: Path) -> None:
    """验证 YAML 结构及依赖图。"""
    workflow = parse_workflow_yaml(yaml_file.read_text(encoding="utf-8-sig"))
    plan = build_dag_plan(workflow)
    app.emit(
        {"valid": True, "workflow_id": workflow.id, "layers": plan.layers},
        f"校验通过  {workflow.id}  {len(workflow.steps)} 个步骤",
    )


@cli.command()
@click.argument("workflow_id_or_yaml")
@click.option("--input-file", type=_FILE, help="JSON 或 YAML 输入，可覆盖样例字段。")
@click.option("--use-sample", is_flag=True, help="使用内置中文样例。")
@click.option("--json", "as_json", is_flag=True, help="输出 JSON。")
@click.pass_obj
def run(
    app: _App, workflow_id_or_yaml: str, input_file: Path | None, use_sample: bool, as_json: bool
) -> None:
    """按 ID 或 YAML 文件启动工作流。"""
    app.as_json = app.as_json or as_json
    workflow = app.workflow(workflow_id_or_yaml)
    inputs = get_sample_inputs(workflow.id) if use_sample else {}
    if input_file:
        values = _read_data(input_file)
        if not isinstance(values, dict):
            raise WorkflowValidationError("输入文件必须是对象。")
        inputs.update(values)
    app.show_run(asyncio.run(app.runner.start_run(workflow, inputs)))


@cli.command()
@click.argument("run_id")
@click.pass_obj
def status(app: _App, run_id: str) -> None:
    """查看运行状态、成本与产物。"""
    app.show_run(app.storage.get_run(run_id), fail_on_error=False)


@cli.command()
@click.argument("run_id", required=False)
@click.option("--run-id", "filter_id", help="仅列出指定运行的审批单。")
@click.option("--all", "include_resolved", is_flag=True, help="包含已处理的审批单。")
@click.pass_obj
def approvals(app: _App, run_id: str | None, filter_id: str | None, include_resolved: bool) -> None:
    """列出待处理的审批单及待审内容。"""
    tickets = app.storage.list_approval_tickets(
        filter_id or run_id, pending_only=not include_resolved
    )
    app.emit(
        [t.model_dump(mode="json") for t in tickets],
        "\n".join(
            f"{t.ticket_id}  {t.run_id}  {t.status}\n{t.prompt}\n{_json(t.payload)}"
            for t in tickets
        )
        or "没有匹配的审批单。",
    )


@cli.command()
@click.argument("ticket_id")
@click.option("--comment", default="")
@click.option("--edit-file", type=_FILE, help="用完整的 JSON 或 YAML 内容替换原审批数据。")
@click.option("--no-resume", is_flag=True, help="通过后等待手动 resume。")
@click.pass_obj
def approve(
    app: _App, ticket_id: str, comment: str, edit_file: Path | None, no_resume: bool
) -> None:
    """通过审批，默认立即续跑。"""
    ticket = app.storage.get_approval_ticket(ticket_id)
    workflow = app.storage.get_run_workflow(ticket.run_id)
    payload = None
    if edit_file:
        step = app.storage.get_step_execution(ticket.run_id, ticket.step_id)
        if step and not HumanApprovalExecutor.allows_edit(step.resolved_config):
            raise WorkflowValidationError("本次审批不允许编辑。")
        payload = _read_data(edit_file)
        if payload is None:
            raise WorkflowValidationError("编辑内容不能为空。")
    app.show_run(
        asyncio.run(
            app.runner.resolve_approval(
                ticket_id,
                workflow,
                "approved",
                comment,
                edited_payload=payload,
                auto_resume=not no_resume,
            )
        )
    )


@cli.command()
@click.argument("ticket_id")
@click.option("--comment", required=True, help="驳回理由。")
@click.pass_obj
def reject(app: _App, ticket_id: str, comment: str) -> None:
    """驳回审批并终止本次运行。"""
    ticket = app.storage.get_approval_ticket(ticket_id)
    workflow = app.storage.get_run_workflow(ticket.run_id)
    result = asyncio.run(app.runner.resolve_approval(ticket_id, workflow, "rejected", comment))
    app.show_run(result, fail_on_error=False)


@cli.command()
@click.argument("run_id")
@click.pass_obj
def resume(app: _App, run_id: str) -> None:
    """从已经持久化的步骤继续执行。"""
    workflow = app.storage.get_run_workflow(run_id)
    app.show_run(asyncio.run(app.runner.resume_run(run_id, workflow)))


@cli.command("export-artifacts")
@click.argument("run_id")
@click.argument("directory", required=False, type=_DIRECTORY)
@click.option("--output-dir", "--out-dir", type=_DIRECTORY, help="导出目录。")
@click.pass_obj
def export_artifacts(
    app: _App, run_id: str, directory: Path | None, output_dir: Path | None
) -> None:
    """导出该次运行的交付文件，保留已有同名文件。"""
    app.storage.get_run(run_id)
    root = (output_dir or directory or Path("artifacts") / run_id).resolve()
    files: dict[Path, str] = {}
    for artifact in app.storage.list_artifacts(run_id):
        name = artifact.name
        windows = PureWindowsPath(name)
        if (
            not name
            or name in {".", ".."}
            or windows.name != name
            or windows.is_reserved()
            or ":" in name
            or name.endswith((".", " "))
        ):
            raise WorkflowValidationError(f"不安全的文件名 {name!r}")
        path = root / name
        if path.exists() or path.is_symlink() or path in files:
            raise WorkflowValidationError(f"文件已存在或重名 {name}")
        content = artifact.content
        files[path] = content if isinstance(content, str) else _json(content)
    root.mkdir(parents=True, exist_ok=True)
    for path, text in files.items():
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    app.emit(
        {"run_id": run_id, "files": [str(p) for p in files]},
        "\n".join(map(str, files)) or "尚无可导出文件。",
    )


@cli.command()
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", type=click.IntRange(1, 65535), default=8000, show_default=True)
@click.option(
    "--static-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="挂载前端构建产物目录，启用单端口全栈服务。",
)
@click.pass_obj
def serve(app: _App, host: str, port: int, static_dir: Path | None) -> None:
    """启动可选的 Web API 服务。"""
    try:
        import uvicorn

        from sopforge.api import create_app
    except ImportError as exc:
        raise WorkflowValidationError("当前安装尚未提供 Web API，请使用本地 CLI 命令。") from exc
    uvicorn.run(create_app(app.settings, static_dir=static_dir), host=host, port=port)


if __name__ == "__main__":
    cli()
