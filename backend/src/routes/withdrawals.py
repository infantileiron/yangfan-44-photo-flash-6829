"""读数撤回接口。

主路径为 /api/withdrawals；同时挂载 /api/recalls 与 /api/withdrawal-orders
作为同义入口，便于不同交接客户端按既有命名习惯接入。
"""

from fastapi import APIRouter, Depends

from src.config.settings import Session
from src.routes.dependencies import analyst, current_account
from src.schemas.requests import WithdrawalRequest
from src.services import withdrawals
from src.services.withdrawals import current_epoch

router = APIRouter(dependencies=[Depends(current_account)])


@router.get("/state")
def withdrawal_state():
    with Session() as db:
        return {"epoch": current_epoch(db)}


@router.get("")
def list_withdrawals():
    return withdrawals.list_withdrawals()


@router.post("", status_code=201)
def submit_withdrawal(body: WithdrawalRequest, account=Depends(analyst)):
    return withdrawals.submit(body.model_dump(exclude_none=False), account.email)


@router.post("/process")
def process_due(account=Depends(analyst)):
    """同步执行到期计算单（撤回重算恢复入口；生产 worker 也在跑同一队列）。"""
    return {"processed": withdrawals.drain_due()}


@router.get("/handoff/{run_id}")
def withdrawal_handoff(run_id: str):
    with Session() as db:
        return withdrawals.handoff_view(db, run_id)


@router.get("/{withdrawal_id}")
def withdrawal_details(withdrawal_id: str):
    return withdrawals.get_withdrawal(withdrawal_id)


@router.post("/{withdrawal_id}/recompute", status_code=202)
def recompute_withdrawal(withdrawal_id: str, account=Depends(analyst)):
    return withdrawals.recompute_for_withdrawal(withdrawal_id)


@router.post("/{withdrawal_id}/resume", status_code=202)
def resume_withdrawal(withdrawal_id: str, account=Depends(analyst)):
    """中断恢复别名：补齐当前纪元重算单并同步 drain 队列。"""
    return withdrawals.recompute_for_withdrawal(withdrawal_id)


# 动作式别名：允许客户端把撤回挂在某张计算单或某个数据批上提交；
# 撤回口径仍按仪器 + 试闪时段全局匹配健康读数。
action_router = APIRouter(dependencies=[Depends(current_account)])


@action_router.post("/runs/{run_id}/withdraw", status_code=201)
def withdraw_for_run(run_id: str, body: WithdrawalRequest, account=Depends(analyst)):
    from src.config.settings import Session
    from src.services import runs as runs_service
    with Session() as db:
        runs_service.require(db, run_id)
    return withdrawals.submit(body.model_dump(exclude_none=False), account.email)


@action_router.post("/datasets/{dataset_id}/withdraw", status_code=201)
def withdraw_for_dataset(dataset_id: str, body: WithdrawalRequest, account=Depends(analyst)):
    from src.config.settings import Session
    from src.services import datasets as datasets_service
    with Session() as db:
        datasets_service.require(db, dataset_id)
    return withdrawals.submit(body.model_dump(exclude_none=False), account.email)


def build_alias_router() -> APIRouter:
    """与主路由同处理函数、同依赖的别名路由（路径根不同）。"""
    alias = APIRouter(dependencies=[Depends(current_account)])
    alias.add_api_route("", list_withdrawals, methods=["GET"])
    alias.add_api_route("", submit_withdrawal, methods=["POST"], status_code=201,
                        dependencies=[Depends(analyst)])
    alias.add_api_route("/state", withdrawal_state, methods=["GET"])
    alias.add_api_route("/process", process_due, methods=["POST"],
                        dependencies=[Depends(analyst)])
    alias.add_api_route("/handoff/{run_id}", withdrawal_handoff, methods=["GET"])
    alias.add_api_route("/{withdrawal_id}", withdrawal_details, methods=["GET"])
    alias.add_api_route("/{withdrawal_id}/recompute", recompute_withdrawal,
                        methods=["POST"], status_code=202, dependencies=[Depends(analyst)])
    return alias


alias_router = build_alias_router()
order_router = build_alias_router()
singular_router = build_alias_router()
withdraw_verb_router = build_alias_router()
