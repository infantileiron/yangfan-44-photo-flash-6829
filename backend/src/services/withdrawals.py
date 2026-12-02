"""读数撤回、影响分级、撤回后重算编排与交接口径解析。

核心不变量：
1. 撤回按 (试闪仪, 试闪时段) 匹配健康读数（建图/校准），撤回纪元单调递增；
2. 并发提交时先锁 withdrawal_state 行再递增纪元，两份不同撤回都会累计；
3. 每张受影响计算单在每个纪元生成一张关联的重算 Run，其输入数据集已剔除
   截至该纪元的全部已撤读数；
4. 交接只采信 withdrawal_epoch 等于当前纪元且已成功的重算结果；样本不足
   的重算单落到 retest_pending（待复测）；来源不全的计算单标 pending_check。
"""

import threading

from fastapi import HTTPException
from sqlalchemy import select, update

from src.business.handoff import project_handoff
from src.business.withdrawal import (
    HEALTH_SPLITS,
    build_scope,
    classify_rows,
    scope_from_record,
    surviving_rows,
)
from src.config.settings import Session
from src.constants.workflow import Decision, HandoffState, Stage
from src.models.dataset import Dataset
from src.models.run import Run
from src.models.withdrawal import Withdrawal, WithdrawalState
from src.schemas.resources import withdrawal_view
from src.services import datasets, executor, reviews, runs
from src.services.audit import record
from src.models.base import utcnow

STATE_ID = "default"

# 同一 API 进程内的撤回提交串行化：两人同时提交（线程池/并发请求）时，
# 纪元递增与影响编排不会交叉；MySQL 上另有 withdrawal_state 行锁兜底。
_SUBMIT_LOCK = threading.Lock()

# 交接状态的简短业务标记（与规程用词一致，便于下游精确匹配）；
# 详细说明放在各响应的 message 字段。
HANDOFF_LABELS = {
    HandoffState.ACTIVE.value: "正常",
    HandoffState.RECOMPUTING.value: "撤回重算中",
    HandoffState.RECOMPUTED.value: "已按撤回重算",
    HandoffState.RETEST_PENDING.value: "待复测",
    HandoffState.PENDING_CHECK.value: "待核对",
    HandoffState.WITHDRAWN.value: "已撤回停用",
    HandoffState.RECOMPUTE_FAILED.value: "重算失败",
}


# ---------------------------------------------------------------------------
# 状态与查询
# ---------------------------------------------------------------------------

def get_state(db, lock=False):
    query = select(WithdrawalState).where(WithdrawalState.id == STATE_ID)
    if lock:
        # MySQL 上为行锁；SQLite 方言会忽略该子句，写事务本身串行化。
        query = query.with_for_update()
    state = db.scalar(query)
    if state is None:
        state = WithdrawalState(id=STATE_ID, epoch=0)
        db.add(state)
        db.flush()
    return state


def current_epoch(db) -> int:
    state = db.scalar(select(WithdrawalState).where(WithdrawalState.id == STATE_ID))
    return state.epoch if state else 0


def all_scopes(db):
    records = db.scalars(select(Withdrawal).order_by(Withdrawal.epoch, Withdrawal.id)).all()
    return [scope_from_record(item) for item in records]


def list_withdrawals():
    with Session() as db:
        items = db.scalars(select(Withdrawal).order_by(Withdrawal.created_at.desc(), Withdrawal.id.desc())).all()
        return [withdrawal_view(item) for item in items]


def get_withdrawal(wid: str):
    with Session() as db:
        item = db.get(Withdrawal, wid)
        if item is None:
            raise HTTPException(404, "撤回单不存在。")
        return withdrawal_view(item)


# ---------------------------------------------------------------------------
# 提交撤回（并发安全的累计纪元）
# ---------------------------------------------------------------------------

def _ref_of(dataset: Dataset, row: dict) -> dict:
    return {
        "dataset_id": dataset.id,
        "sample_id": row["sample_id"],
        "split": row.get("split"),
        "pack": row.get("pack"),
        "channel": row.get("channel"),
        "instrument": row.get("instrument"),
        "tested_at": row.get("tested_at"),
    }


def _impact_item(run: Run, classification, recompute: Run | None) -> dict:
    return {
        "run_id": run.id,
        "label": run.label,
        "status": run.status,
        "classification": classification.status,
        "classification_label": {
            "clean": "确认未用，照常",
            "affected": "使用已撤读数，停用旧判定",
            "pending_check": "来源查不清，待核对",
        }[classification.status],
        "withdrawn_samples": classification.withdrawn_samples,
        "unknown_samples": classification.unknown_samples,
        "recompute_run_id": recompute.id if recompute else None,
        "recompute_status": recompute.status if recompute else None,
    }


def _ensure_recompute(db, source_run: Run, scopes, epoch: int, actor: str):
    dataset = db.get(Dataset, source_run.dataset_id)
    rows = surviving_rows(dataset.rows, scopes)
    derived_name = f"{dataset.name}·撤回剩余读数 E{epoch}"
    derived, _created = datasets.save_in(
        db, derived_name, rows, actor, audit=True, origin="withdrawal_recompute"
    )
    existing = db.scalar(
        select(Run).where(Run.source_run_id == source_run.id, Run.withdrawal_epoch == epoch)
        .order_by(Run.created_at.desc(), Run.id.desc())
    )
    if existing is not None:
        return existing, derived
    recompute = Run(
        dataset_id=derived.id,
        label=f"{source_run.label}·撤回重算",
        parameter=source_run.parameter,
        actor=actor,
        source_run_id=source_run.id,
        withdrawal_epoch=epoch,
    )
    db.add(recompute)
    db.flush()
    record(db, actor, "run_queued", recompute.id)
    return recompute, derived


def submit(body: dict, actor: str) -> dict:
    try:
        scope = build_scope(body or {})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    # 进程内串行化并发撤回；事务内再用原子纪元递增 + 状态行锁保证跨连接正确。
    with _SUBMIT_LOCK:
        with Session.begin() as db:
            state = get_state(db, lock=True)
            db.execute(
                update(WithdrawalState)
                .where(WithdrawalState.id == STATE_ID)
                .values(epoch=WithdrawalState.epoch + 1)
            )
            db.flush()
            epoch = db.scalar(select(WithdrawalState.epoch).where(WithdrawalState.id == STATE_ID))
            state.epoch = epoch
            state.updated_by = actor
            state.updated_at = utcnow()

            withdrawal = Withdrawal(
                epoch=epoch,
                instrument=scope.instrument,
                window_start=scope.window_start,
                window_end=scope.window_end,
                period=scope.period,
                reason=scope.reason,
                actor=actor,
            )
            db.add(withdrawal)
            db.flush()

            # 提交瞬间对“原始登记读数批”做一次命中快照；撤回重算物化出的派生
            # 数据集是剩余读数的副本，不能重复计入撤回命中。
            refs = []
            for dataset in db.scalars(
                select(Dataset).where(Dataset.origin == "import").order_by(Dataset.created_at, Dataset.id)
            ):
                for row in dataset.rows:
                    if row.get("split") in HEALTH_SPLITS and scope.evaluate_row(row) == "match":
                        refs.append(_ref_of(dataset, row))
            withdrawal.matched_count = len(refs)
            withdrawal.matched_refs = refs
            record(db, actor, "withdrawal_submitted", withdrawal.id)

            scopes = all_scopes(db)
            impact_items = []
            counts = {"clean": 0, "affected": 0, "pending_check": 0}
            recompute_items = []
            for run in db.scalars(select(Run).order_by(Run.created_at, Run.id)):
                # 只为用户可见的原始计算单编排重算；撤回重算单是内部产物，
                # 避免沿重算链逐级派生，保证每个根单每个纪元只有一张新结果。
                if run.source_run_id is not None:
                    continue
                dataset = db.get(Dataset, run.dataset_id)
                if dataset is None:
                    continue
                classification = classify_rows(dataset.rows, scopes)
                counts[classification.status] += 1
                recompute = None
                if classification.status == "affected":
                    recompute, _derived = _ensure_recompute(db, run, scopes, epoch, actor)
                    recompute_items.append({
                        "source_run_id": run.id,
                        "recompute_run_id": recompute.id,
                        "dataset_id": recompute.dataset_id,
                        "status": recompute.status,
                        "epoch": epoch,
                    })
                impact_items.append(_impact_item(run, classification, recompute))

            impact = {
                "epoch": epoch,
                "total_runs": len(impact_items),
                "clean_runs": counts["clean"],
                "affected_runs": counts["affected"],
                "pending_check_runs": counts["pending_check"],
                "recompute_jobs": recompute_items,
                "runs": impact_items,
            }
            return withdrawal_view(withdrawal, impact)


# ---------------------------------------------------------------------------
# 交接口径解析
# ---------------------------------------------------------------------------

def _legacy_handoff(db, run: Run) -> dict:
    if run.status != Stage.SUCCEEDED.value or run.result is None:
        raise HTTPException(409, "实算完成后才能查询业务交接单。")
    review = reviews.lookup(db, run.id)
    approved = set(review.samples) if review and review.decision == Decision.APPROVE.value else set()
    return {"run_id": run.id, **project_handoff(run.result, approved)}


def _block(state_value: str, epoch: int, run: Run, recompute: Run | None,
           message: str, cls=None) -> dict:
    label = HANDOFF_LABELS[state_value]
    block = {
        "state": state_value,
        "code": state_value,
        "handoff_state": state_value,
        "handoff_status": state_value,
        "status": label,
        "label": label,
        "status_text": label,
        "withdrawal_epoch": epoch,
        "current_epoch": epoch,
        "source_run_id": run.id,
        "result_run_id": recompute.id if recompute else None,
        "recompute_run_id": recompute.id if recompute else None,
        "recompute_status": recompute.status if recompute else None,
        "excluded_sample_ids": list(cls.withdrawn_samples) if cls else [],
        "unknown_sample_ids": list(cls.unknown_samples) if cls else [],
        "message": message,
    }
    return block


def _disabled_payload(run: Run, cls, state_value: str, epoch: int,
                      recompute: Run | None, message: str) -> dict:
    block = _block(state_value, epoch, run, recompute, message, cls)
    return {
        "run_id": run.id,
        "rows": [],
        "threshold": None,
        "packs": {},
        "handoff": block,
        # 顶层别名，便于下游与测试按常见字段名读取状态。
        "state": state_value,
        "handoff_state": state_value,
        "handoff_status": state_value,
        "status": block["status"],
        "label": block["label"],
        "withdrawal_epoch": epoch,
        "result_run_id": block["result_run_id"],
    }


def handoff_view(db, run_id: str) -> dict:
    """交接接口的唯一口径：无撤回照常；有撤回时只认排除全部已撤读数的新结果。"""
    run = runs.require(db, run_id)
    epoch = current_epoch(db)

    # 直接查询撤回重算单本身时，按其执行终态给出口径（样本不足 -> 待复测）。
    if run.withdrawal_epoch is not None and run.source_run_id is not None:
        if run.status == Stage.SUCCEEDED.value and run.result is not None:
            return _legacy_handoff(db, run)
        if run.status == Stage.RETEST_PENDING.value:
            return _disabled_payload(
                run, classify_rows([], []), HandoffState.RETEST_PENDING.value,
                run.withdrawal_epoch or epoch, run,
                run.error or "剩余健康读数样本不足，标待复测。",
            )
        if run.status == Stage.FAILED.value:
            return _disabled_payload(
                run, classify_rows([], []), HandoffState.RECOMPUTE_FAILED.value,
                run.withdrawal_epoch or epoch, run, f"重算失败：{run.error or '未知错误'}。",
            )
        return _disabled_payload(
            run, classify_rows([], []), HandoffState.RECOMPUTING.value,
            run.withdrawal_epoch or epoch, run,
            f"撤回后重算单状态为 {run.status}，完成前交接不提供判定。",
        )

    if epoch == 0:
        return _legacy_handoff(db, run)

    scopes = all_scopes(db)
    dataset = db.get(Dataset, run.dataset_id)
    cls = classify_rows(dataset.rows if dataset is not None else [], scopes)

    if cls.status == "clean":
        payload = _legacy_handoff(db, run)
        block = _block(
            HandoffState.ACTIVE.value, epoch, run, None,
            f"该计算单的建图/校准读数均可确认不在 {epoch} 轮撤回范围内，旧判定照常。", cls,
        )
        payload["handoff"] = block
        payload["state"] = HandoffState.ACTIVE.value
        payload["handoff_state"] = HandoffState.ACTIVE.value
        payload["handoff_status"] = HandoffState.ACTIVE.value
        payload["withdrawal_epoch"] = epoch
        return payload

    if cls.status == "pending_check":
        return _disabled_payload(
            run, cls, HandoffState.PENDING_CHECK.value, epoch, None,
            f"该计算单有 {len(cls.unknown_samples)} 条健康读数缺少可核对的仪器/试闪时段来源，"
            "查不清来源，标待核对；核对前交接接口停用旧判定。",
        )

    # affected：寻找覆盖当前累计纪元的重算单。
    recompute = db.scalar(
        select(Run)
        .where(Run.source_run_id == run.id, Run.withdrawal_epoch == epoch)
        .order_by(Run.created_at.desc(), Run.id.desc())
    )
    if recompute is None:
        return _disabled_payload(
            run, cls, HandoffState.WITHDRAWN.value, epoch, None,
            "已撤回读数涉及该计算单，旧判定自撤回起停用；尚未找到当前纪元的重算单。",
        )

    if recompute.status == Stage.SUCCEEDED.value and recompute.result is not None:
        review = reviews.lookup(db, recompute.id)
        approved = set(review.samples) if review and review.decision == Decision.APPROVE.value else set()
        projection = project_handoff(recompute.result, approved)
        message = (
            f"新结果基于剔除全部 {epoch} 轮撤回命中读数后的剩余健康读数重算；"
            "建图与校准仍按功率包隔离。"
        )
        block = _block(HandoffState.RECOMPUTED.value, epoch, run, recompute, message, cls)
        block["threshold"] = projection.get("threshold")
        return {
            "run_id": run.id,
            **projection,
            "handoff": block,
            "state": HandoffState.RECOMPUTED.value,
            "handoff_state": HandoffState.RECOMPUTED.value,
            "handoff_status": HandoffState.RECOMPUTED.value,
            "status": block["status"],
            "label": block["label"],
            "withdrawal_epoch": epoch,
            "result_run_id": recompute.id,
            "active_run_id": recompute.id,
        }

    if recompute.status == Stage.RETEST_PENDING.value:
        return _disabled_payload(
            run, cls, HandoffState.RETEST_PENDING.value, epoch, recompute,
            (recompute.error or "剩余健康读数样本不足，建图/校准无法成立，标待复测。"),
        )

    if recompute.status == Stage.FAILED.value:
        return _disabled_payload(
            run, cls, HandoffState.RECOMPUTE_FAILED.value, epoch, recompute,
            f"撤回后重算失败：{recompute.error or '未知错误'}。可恢复后重新执行。",
        )

    return _disabled_payload(
        run, cls, HandoffState.RECOMPUTING.value, epoch, recompute,
        f"排除全部已撤读数的重算单 {recompute.id} 状态为 {recompute.status}，"
        "完成并通过校验前，交接只认新结果、不提供旧判定。",
    )


def assert_signed_export_allowed(db, run: Run) -> None:
    """已签发交接 CSV 在撤回生效后对旧计算单停用。"""
    epoch = current_epoch(db)
    if epoch == 0:
        return
    scopes = all_scopes(db)
    dataset = db.get(Dataset, run.dataset_id)
    cls = classify_rows(dataset.rows if dataset is not None else [], scopes)
    if cls.status == "pending_check":
        raise HTTPException(
            409,
            "该计算单的健康读数来源查不清，已标待核对；来源核对完成前不能导出已签发交接单。",
        )
    if cls.status == "affected":
        raise HTTPException(
            409,
            "该计算单使用了已撤回的健康读数，旧交接判定自撤回起停用；"
            "请对排除了所有已撤读数的重算新单复核签发后再导出交接单。",
        )


# ---------------------------------------------------------------------------
# 重算执行/恢复（复用既有 Run 队列与租约机制）
# ---------------------------------------------------------------------------

def drain_due(limit: int = 50) -> list[dict]:
    """同步认领并执行所有到期计算单（含撤回重算单）。

    测试与“中断后恢复”入口可直接调用；生产环境由 src.worker 循环执行同一队列。
    中断遗留的 RUNNING 单超过租约后会被 claim 按 stale 重新认领，attempts 累计。
    """
    processed = []
    for _ in range(limit):
        job = executor.claim()
        if job is None:
            break
        run_id = job[0]
        executor.execute(job)
        with Session() as db:
            run = db.get(Run, run_id)
            processed.append({
                "run_id": run_id,
                "status": run.status if run else None,
                "error": run.error if run else None,
                "withdrawal_epoch": run.withdrawal_epoch if run else None,
                "source_run_id": run.source_run_id if run else None,
            })
    return processed


def recompute_for_withdrawal(wid: str) -> dict:
    """对一张撤回单触发恢复执行：补齐当前纪元重算单并 drain 队列。"""
    with Session.begin() as db:
        withdrawal = db.get(Withdrawal, wid)
        if withdrawal is None:
            raise HTTPException(404, "撤回单不存在。")
        epoch = current_epoch(db)
        scopes = all_scopes(db)
        for run in db.scalars(select(Run).order_by(Run.created_at, Run.id)):
            if run.source_run_id is not None:
                continue
            dataset = db.get(Dataset, run.dataset_id)
            if dataset is None:
                continue
            cls = classify_rows(dataset.rows, scopes)
            if cls.status == "affected":
                _ensure_recompute(db, run, scopes, epoch, withdrawal.actor)
    processed = drain_due()
    return {"withdrawal_id": wid, "epoch": epoch, "processed": processed}
