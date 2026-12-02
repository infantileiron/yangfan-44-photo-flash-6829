"""读数撤回的纯业务口径：仪器 + 试闪时段匹配、来源分级与剩余读数筛选。

不依赖数据库，方便在测试与服务层之间复用。所有时间均按朴素本地时间比较，
与 CSV 中登记的文本口径保持一致。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

# 健康建模记录只包含建图与校准两种用途；待发读数是待判定通道，不在撤回对象内。
HEALTH_SPLITS = ("建图", "校准")

DATETIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d",
)

# 行内时间字段可能的表头别名（归一化后统一存入 tested_at）。
INSTRUMENT_KEYS = (
    "instrument", "instrument_id", "instrument_code", "instrument_no",
    "instrument_number", "device", "device_id", "device_no", "meter", "meter_id",
    "tester", "tester_id", "apparatus", "instrument_name",
    "试闪仪", "试闪仪编号", "仪器", "仪器编号", "仪器号", "仪器代码",
    "设备", "设备编号", "设备号", "仪表编号",
)
TIME_KEYS = (
    "tested_at", "tested_time", "test_time", "flash_at", "flash_time",
    "measured_at", "measure_time", "measurement_at", "recorded_at",
    "timestamp", "time", "datetime", "occurred_at",
    "试闪时间", "试闪时刻", "试闪时点", "测试时间", "检测时间",
    "测量时间", "采集时间", "登记时间", "时间",
)
PERIOD_KEYS = (
    "period", "time_slot", "timeslot", "slot", "window", "time_window",
    "time_range", "range", "session", "shift", "batch_period",
    "试闪时段", "时段", "时间段", "班次", "档期",
)

_CORE_KEYS = ("sample_id", "split", "pack", "channel", "recycle", "drop", "output", "pulse")

_RANGE_SPLIT_RE = re.compile(r"\s*(?:~|～|—|–|至|到|->|→|\|)\s*")
_DATE_RE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")
_CLOCK_RE = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")


def parse_datetime(value) -> datetime | None:
    """宽容解析 CSV/请求中的时间文本；无法解析返回 None。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    # 去掉尾随的时区标记（本系统按朴素时间口径登记）。
    text = re.sub(r"[Zz]$|[+-]\d{2}:?\d{2}$", "", text).strip()
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    # 形如 2026-11-29 09:00（秒可缺）等被格式覆盖；这里兜底抽取日期+时钟。
    date_match = _DATE_RE.search(text)
    if date_match:
        y, m, d = (int(x) for x in date_match.groups())
        clock = _CLOCK_RE.search(text[date_match.end():])
        hour = minute = second = 0
        if clock:
            hour, minute = int(clock.group(1)), int(clock.group(2))
            second = int(clock.group(3) or 0)
        try:
            return datetime(y, m, d, hour, minute, second)
        except ValueError:
            return None
    return None


def parse_range_text(text) -> tuple[datetime | None, datetime | None] | None:
    """解析 “起 ~ 止” 一类时段文本；两端都解析不出时返回 None。"""
    if not text:
        return None
    raw = str(text).strip()
    # 先尝试把整段当单个时间点。
    single = parse_datetime(raw)
    parts = _RANGE_SPLIT_RE.split(raw, maxsplit=1)
    if len(parts) == 2:
        start = parse_datetime(parts[0])
        end = parse_datetime(parts[1])
        if start or end:
            return start, end
    # 形如 “2026-11-29 09:00-12:00”：日期只写一次，第二段只有时钟。
    date_match = _DATE_RE.search(raw)
    if date_match:
        clocks = list(_CLOCK_RE.finditer(raw))
        if len(clocks) >= 2:
            y, m, d = (int(x) for x in date_match.groups())
            def at(clock_match):
                return datetime(y, m, d, int(clock_match.group(1)),
                                int(clock_match.group(2)), int(clock_match.group(3) or 0))
            return at(clocks[0]), at(clocks[-1])
    if single is not None:
        return single, None
    return None


@dataclass
class WithdrawalScope:
    instrument: str
    window_start: datetime | None = None
    window_end: datetime | None = None
    period: str | None = None
    reason: str = ""
    epoch: int = 0
    id: str | None = None

    @property
    def has_window(self) -> bool:
        return self.window_start is not None or self.window_end is not None

    def time_verdict(self, row: dict) -> str:
        """返回时间坐标判定：match / no / unknown。"""
        raw_time = row.get("tested_at")
        raw_text = str(raw_time or "").strip()
        row_dt = parse_datetime(raw_time)

        if self.period and not self.has_window:
            label = str(self.period).strip()
            if raw_text == label:
                return "match"
            scope_range = parse_range_text(label)
            if scope_range is not None and (scope_range[0] or scope_range[1]):
                row_range = parse_range_text(raw_text) if raw_text else None
                if row_range and (row_range[0] or row_range[1]):
                    return self._range_overlap(row_range, scope_range)
                if row_dt is not None:
                    return "match" if self._point_in_range(row_dt, scope_range) else "no"
            # 时段标签与行内时间文本互相包含时视为同一时段。
            if label and (label in raw_text or raw_text in label):
                return "match"
            return "no"

        if not self.has_window:
            if self.period and self.period in raw_text:
                return "match"
            return "unknown"

        if row_dt is not None:
            return "match" if self._point_in_range(row_dt, (self.window_start, self.window_end)) else "no"

        # 行时间是一段文本区间时，按区间重叠判定。
        row_range = parse_range_text(raw_text) if raw_text else None
        if row_range and (row_range[0] or row_range[1]):
            return self._range_overlap(row_range, (self.window_start, self.window_end))
        # 时间完全无法解析：来源时间口径不清。
        return "unknown" if raw_text else "unknown"

    @staticmethod
    def _point_in_range(point: datetime, bounds: tuple[datetime | None, datetime | None]) -> bool:
        start, end = bounds
        if start and point < start:
            return False
        if end and point > end:
            return False
        return True

    @staticmethod
    def _range_overlap(row_range, scope_range) -> str:
        rs, re_ = row_range
        ws, we = scope_range
        if rs and we and rs > we:
            return "no"
        if re_ and ws and re_ < ws:
            return "no"
        return "match"

    def evaluate_row(self, row: dict) -> str:
        """对一条读数判定：match（命中撤回）/ no（可确认不命中）/ unknown（来源不清）。"""
        if row.get("split") not in HEALTH_SPLITS:
            return "no"
        instrument = str(row.get("instrument") or "").strip()
        if not instrument:
            return "unknown"
        if instrument != self.instrument:
            return "no"
        return self.time_verdict(row)


@dataclass
class Classification:
    status: str  # clean / affected / pending_check
    withdrawn_samples: list[str] = field(default_factory=list)
    unknown_samples: list[str] = field(default_factory=list)
    matched_by: dict[str, str] = field(default_factory=dict)  # sample_id -> withdrawal id


def classify_rows(rows: list[dict], scopes: list[WithdrawalScope]) -> Classification:
    """按累计撤回口径对一个数据集的健康读数分级。

    - affected：存在被任一已撤范围命中的健康读数；
    - pending_check：没有命中，但存在仪器/时间来源不全、无法确认的健康读数；
    - clean：所有健康读数都能确认不落在任何撤回范围内。
    """
    result = Classification(status="clean")
    if not scopes:
        return result
    for row in rows:
        if row.get("split") not in HEALTH_SPLITS:
            continue
        sample_id = str(row.get("sample_id") or "")
        verdict = "no"
        matched_scope = None
        unknown = False
        for scope in scopes:
            v = scope.evaluate_row(row)
            if v == "match":
                verdict = "match"
                matched_scope = scope.id or f"epoch-{scope.epoch}"
                break
            if v == "unknown":
                unknown = True
        if verdict == "match":
            result.withdrawn_samples.append(sample_id)
            result.matched_by[sample_id] = matched_scope or ""
        elif unknown:
            result.unknown_samples.append(sample_id)
    if result.withdrawn_samples:
        result.status = "affected"
    elif result.unknown_samples:
        result.status = "pending_check"
    return result


def surviving_rows(rows: list[dict], scopes: list[WithdrawalScope]) -> list[dict]:
    """剔除所有已确认撤回的健康读数，保留其余全部读数（含待发与来源待核行）。"""
    classification = classify_rows(rows, scopes)
    withdrawn = set(classification.withdrawn_samples)
    return [row for row in rows if str(row.get("sample_id") or "") not in withdrawn]


def scope_from_record(record) -> WithdrawalScope:
    """从 ORM Withdrawal 行构造判定范围。"""
    return WithdrawalScope(
        instrument=record.instrument,
        window_start=record.window_start,
        window_end=record.window_end,
        period=record.period,
        reason=record.reason or "",
        epoch=record.epoch,
        id=record.id,
    )


def build_scope(payload: dict) -> WithdrawalScope:
    """从撤回请求的宽松字段构造范围；口径不成立时抛 ValueError（由路由转 422）。"""
    def first(*names):
        for name in names:
            value = payload.get(name)
            if value is not None and str(value).strip() != "":
                return value
        return None

    instrument = first("instrument", "instrument_id", "instrument_code", "instrument_no",
                      "instrument_number", "device", "device_id", "device_no", "meter",
                      "meter_id", "tester", "tester_id", "apparatus",
                      "试闪仪", "试闪仪编号", "仪器", "仪器编号", "仪器号", "设备编号")
    if instrument is None:
        raise ValueError("请指定出偏差的试闪仪编号（instrument）。")
    instrument = str(instrument).strip()[:120]

    reason = first("reason", "note", "remark", "cause", "说明", "原因")
    reason = str(reason).strip() if reason is not None else ""

    period = first("period", "time_slot", "timeslot", "slot", "window_label",
                  "time_period", "shift", "试闪时段", "时段", "时间段", "班次")
    window_text = first("window", "time_range", "range", "timewindow", "window_range",
                       "时段范围")
    start_raw = first("start_at", "start_time", "window_start", "time_from", "from_time",
                      "begin_at", "started_at", "start", "起", "开始时间")
    end_raw = first("end_at", "end_time", "window_end", "time_to", "to_time",
                    "finish_at", "ended_at", "end", "止", "结束时间")
    date_raw = first("date", "day", "run_date", "测试日期", "日期")

    start = parse_datetime(start_raw) if start_raw is not None else None
    end = parse_datetime(end_raw) if end_raw is not None else None

    # 单一时间范围文本（如 “2026-11-29 09:00~12:00”）。
    if (start is None or end is None) and window_text is not None:
        parsed = parse_range_text(window_text)
        if parsed:
            start = start or parsed[0]
            end = end or parsed[1]
        if period is None:
            period = str(window_text).strip()

    # 只给日期 + 可选时分：补成当天 [00:00, 23:59:59] 或结合 start/end 时钟。
    if start is None and end is None and date_raw is not None:
        day = parse_datetime(date_raw)
        if day is not None:
            start = day.replace(hour=0, minute=0, second=0, microsecond=0)
            end = start + timedelta(days=1) - timedelta(seconds=1)

    if start is not None and end is not None and start > end:
        raise ValueError("试闪时段的开始时间不能晚于结束时间。")
    if start is None and end is None and period is None:
        raise ValueError("请指定试闪时段（起止时间，或时段标签）。")

    if period is not None:
        period = str(period).strip()[:200]
    return WithdrawalScope(instrument=instrument, window_start=start, window_end=end,
                           period=period, reason=reason[:1000])
