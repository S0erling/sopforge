"""Packaged workflows and self-contained examples. Reading a sample never fetches its URLs."""

from __future__ import annotations

from copy import deepcopy
from importlib.resources import files
from typing import Any

from sopforge.domain.errors import ResourceNotFoundError
from sopforge.domain.models import WorkflowSpec
from sopforge.engine import build_dag_plan, parse_workflow_yaml
from sopforge.storage import Storage

_BLUEPRINTS = {
    "content-repurposing-sop": "content_repurposing.yaml",
    "competitor-intel-digest-sop": "competitor_intel_digest.yaml",
    "freelance-proposal-sop": "freelance_proposal_sop.yaml",
}

_SAMPLES = {
    "content-repurposing-sop": {
        "topic": "社区烘焙店的晚间预售",
        "audience": "社区门店店主",
        "source_text": (
            "巷口面包房每晚七点盘点，试验前的四周平均每天剩下 18 个面包。\n"
            "店员在下午四点把三种当日面包发到邻里群，顾客先预订，六点后到店取。\n"
            "试行两周后，每天平均剩下 7 个，店员每天多花 12 分钟登记。\n"
            "雨天到店率仍然偏低，下一轮只在雨天测试取货提醒。"
        ),
        "cta": "你的店每天几点盘点？留言说说最容易剩下的那款产品。",
    },
    "competitor-intel-digest-sop": {
        "industry": "跨境电商库存管理",
        "audience": "正在选择多仓工具的出海品牌运营负责人",
        "source_uri": "inline://research/cross-border-inventory",
        "items": [
            {
                "id": "harbor-pricing",
                "title": "港湾云仓下调多仓套餐月费",
                "summary": "三仓版从每月 899 元调整为 699 元，月订单上限仍为两万单。",
                "source": "港湾云仓价格公告",
                "url": "https://harbor.example/pricing/three-sites",
                "published_at": "2026-06-15",
            },
            {
                "id": "pine-sync",
                "title": "松塔订单台上线海外仓库存同步接口",
                "summary": "首批支持欧洲两家海外仓，库存同步间隔由一小时缩短到十分钟。",
                "source": "松塔产品日志",
                "url": "https://pine.example/releases/warehouse-sync",
                "published_at": "2026-06-16",
            },
            {
                "id": "tidal-returns",
                "title": "潮汐助手推出退货质检工单",
                "summary": "仓库可上传验货照片，运营审核后决定重新上架或报损。",
                "source": "潮汐帮助中心",
                "url": "https://tidal.example/returns/inspection",
                "published_at": "2026-06-17",
            },
        ],
    },
    "freelance-proposal-sop": {
        "client_name": "澄岸家居供应链有限公司",
        "project_name": "经销商订单对账门户",
        "brief": (
            "业务员按月导入订单明细，自动标识重复单号和缺失金额。\n"
            "经销商仅能查看自己的账单，可逐单提交带凭证的差异反馈。\n"
            "财务复核差异后锁定账期，导出带操作记录的结算表。"
        ),
        "budget_cny": 42000,
        "timeline_weeks": 4,
        "daily_rate_cny": 2600,
    },
}


def get_builtin_blueprint_yaml(workflow_id: str) -> str:
    if workflow_id not in _BLUEPRINTS:
        raise ResourceNotFoundError(f"Unknown built-in workflow: {workflow_id}")
    return files(__package__).joinpath(_BLUEPRINTS[workflow_id]).read_text(encoding="utf-8")


def get_builtin_blueprint(workflow_id: str) -> WorkflowSpec:
    workflow = parse_workflow_yaml(get_builtin_blueprint_yaml(workflow_id))
    build_dag_plan(workflow)
    return workflow


def load_builtin_blueprints() -> list[WorkflowSpec]:
    return [get_builtin_blueprint(key) for key in _BLUEPRINTS]


def get_sample_inputs(workflow_id: str) -> dict[str, Any]:
    if workflow_id not in _SAMPLES:
        raise ResourceNotFoundError(f"No sample inputs for workflow: {workflow_id}")
    return deepcopy(_SAMPLES[workflow_id])


def seed_builtin_blueprints(storage: Storage) -> list[WorkflowSpec]:
    workflows = load_builtin_blueprints()
    with storage.transaction():
        for workflow in workflows:
            storage.save_workflow(workflow)
    return workflows
