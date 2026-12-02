from enum import Enum


class Role(str, Enum):
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class Stage(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # 撤回后用剩余健康读数重算，但样本不足以形成新判定：业务上等待补测。
    RETEST_PENDING = "retest_pending"


class Decision(str, Enum):
    APPROVE = "approve"
    HOLD = "hold"


class WithdrawalStatus(str, Enum):
    COMMITTED = "committed"


class HandoffState(str, Enum):
    """交接接口对一张计算单的撤回处置状态。"""

    ACTIVE = "active"                # 无撤回或确认未用，旧判定照常
    RECOMPUTING = "recomputing"      # 已撤回，排除全部已撤读数的新结果在算
    RECOMPUTED = "recomputed"        # 新结果已就绪并成为唯一有效交接
    RETEST_PENDING = "retest_pending"  # 剩余样本不足，标待复测
    PENDING_CHECK = "pending_check"  # 来源查不清，标待核对
    WITHDRAWN = "withdrawn"          # 旧判定已停用，尚无有效新结果
    RECOMPUTE_FAILED = "recompute_failed"
