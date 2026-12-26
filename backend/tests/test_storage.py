from __future__ import annotations

from sopforge.domain.models import AuditEvent, RunRecord, WorkflowSpec
from sopforge.storage import Storage


def test_storage_round_trip(database_path) -> None:
    storage = Storage(database_path)
    workflow = WorkflowSpec(
        id="store", name="Store", steps=[{"id": "one", "name": "One", "type": "x"}]
    )
    storage.save_workflow(workflow)
    run = storage.create_run(RunRecord(workflow_id=workflow.id))
    storage.record_audit(AuditEvent(run_id=run.run_id, event_type="created"))
    storage.close()

    restarted = Storage(database_path)
    assert restarted.get_workflow("store").name == "Store"
    assert restarted.get_run(run.run_id).workflow_id == "store"
    assert restarted.list_audit_events(run.run_id)[0].event_type == "created"
    restarted.close()
