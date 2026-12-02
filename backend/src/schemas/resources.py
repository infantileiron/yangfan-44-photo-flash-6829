from datetime import datetime, timezone


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author,
        "origin": getattr(dataset, "origin", "import"), "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "status": run.status, "error": run.error, "actor": run.actor,
        "source_run_id": getattr(run, "source_run_id", None),
        "withdrawal_epoch": getattr(run, "withdrawal_epoch", None),
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def withdrawal_view(withdrawal, impact=None):
    item = {
        "id": withdrawal.id,
        "epoch": withdrawal.epoch,
        "instrument": withdrawal.instrument,
        "window_start": utc(withdrawal.window_start),
        "window_end": utc(withdrawal.window_end),
        "period": withdrawal.period,
        "reason": withdrawal.reason or "",
        "actor": withdrawal.actor,
        "status": withdrawal.status,
        "matched_count": withdrawal.matched_count,
        "matched_samples": [ref.get("sample_id") for ref in (withdrawal.matched_refs or [])],
        "matched_refs": withdrawal.matched_refs or [],
        "created_at": utc(withdrawal.created_at),
    }
    if impact is not None:
        item["impact"] = impact
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}
