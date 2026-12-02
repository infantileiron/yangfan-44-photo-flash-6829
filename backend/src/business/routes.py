from fastapi import APIRouter

from src.config.settings import Session
from src.services import withdrawals

router = APIRouter()


@router.get("/domain/flash-dispatch/{run_id}", summary="领包留仓交接")
def get_handoff(run_id: str):
    # 交接口径集中在 withdrawals.handoff_view：
    # 无撤回时保持原有投影；撤回后按影响分级返回停用/待核对/重算中/待复测/新结果。
    with Session() as db:
        return withdrawals.handoff_view(db, run_id)
