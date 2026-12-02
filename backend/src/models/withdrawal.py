from datetime import datetime

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.constants.workflow import WithdrawalStatus
from src.models.base import Base, new_id, utcnow


class WithdrawalState(Base):
    """累计撤回纪元的单行状态（id 固定为 default）。

    两人同时提交撤回时，事务先锁该行再递增 epoch，保证重算结果能判断自己
    是否排除了“所有已撤读数”。
    """

    __tablename__ = "withdrawal_state"
    id: Mapped[str] = mapped_column(String(8), primary_key=True, default="default")
    epoch: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(nullable=True)


class Withdrawal(Base):
    """一张按试闪仪与试闪时段撤回健康读数的撤回单。"""

    __tablename__ = "withdrawals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    epoch: Mapped[int] = mapped_column(Integer, index=True)
    instrument: Mapped[str] = mapped_column(String(120), index=True)
    # 时段既可以是起止时间窗，也可以是登记的时段标签（如“2026-11-29 上午”）。
    window_start: Mapped[datetime | None] = mapped_column(nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(nullable=True)
    period: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default=WithdrawalStatus.COMMITTED.value)
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    # 提交时按全库读数快照命中的具体行：[{dataset_id, sample_id, split, pack, ...}]
    matched_refs: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
