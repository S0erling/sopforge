"""Global approval inbox and review decisions."""

from fastapi import APIRouter

from sopforge.api.deps import Services
from sopforge.api.schemas import ApprovalInboxItem, ResolveApprovalRequest, RunDetailResponse
from sopforge.domain.models import ApprovalStatus, ApprovalTicket
from sopforge.storage import Storage

from .runs import inbox_item, run_detail

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _item(storage: Storage, ticket: ApprovalTicket) -> ApprovalInboxItem:
    workflow = storage.get_run_workflow(ticket.run_id)
    execution = storage.get_step_execution(ticket.run_id, ticket.step_id)
    return inbox_item(ticket, workflow, execution)


@router.get("")
def list_approvals(
    services: Services, status: ApprovalStatus | None = None, run_id: str | None = None
) -> list[ApprovalInboxItem]:
    tickets = services.storage.list_approval_tickets(
        run_id, pending_only=status == ApprovalStatus.PENDING
    )
    if status is not None:
        tickets = [ticket for ticket in tickets if ticket.status == status]
    tickets.sort(key=lambda t: (t.status == ApprovalStatus.PENDING, t.created_at), reverse=True)
    return [_item(services.storage, ticket) for ticket in tickets]


@router.get("/{ticket_id}")
def get_approval(ticket_id: str, services: Services) -> ApprovalInboxItem:
    return _item(services.storage, services.storage.get_approval_ticket(ticket_id))


@router.post("/{ticket_id}/resolve")
async def resolve_approval(
    ticket_id: str, request: ResolveApprovalRequest, services: Services
) -> RunDetailResponse:
    ticket = services.storage.get_approval_ticket(ticket_id)
    workflow = services.storage.get_run_workflow(ticket.run_id)
    run = await services.runner.resolve_approval(
        ticket_id,
        workflow,
        request.decision,
        request.comment,
        request.edited_payload,
        auto_resume=request.auto_resume,
    )
    return run_detail(services.storage, run)
