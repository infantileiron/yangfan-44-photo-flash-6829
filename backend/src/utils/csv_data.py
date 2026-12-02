import csv
import hashlib
import io
import json
import math

# 标准读数八列（顺序即官方表头顺序）。
CORE_KEYS = ("sample_id", "split", "pack", "channel", "recycle", "drop", "output", "pulse")

# 撤回口径新增的两列的常见表头别名 -> 规范化键。
INSTRUMENT_HEADER_ALIASES = {
    "instrument": "instrument", "instrument_id": "instrument",
    "instrument_code": "instrument", "instrument_no": "instrument",
    "instrument_number": "instrument", "instrument_name": "instrument",
    "device": "instrument", "device_id": "instrument", "device_no": "instrument",
    "meter": "instrument", "meter_id": "instrument", "tester": "instrument",
    "tester_id": "instrument", "apparatus": "instrument",
    "试闪仪": "instrument", "试闪仪编号": "instrument", "仪器": "instrument",
    "仪器编号": "instrument", "仪器号": "instrument", "仪器代码": "instrument",
    "设备": "instrument", "设备编号": "instrument", "设备号": "instrument",
    "仪表编号": "instrument",
}
TIME_HEADER_ALIASES = {
    "tested_at": "tested_at", "tested_time": "tested_at", "test_time": "tested_at",
    "flash_at": "tested_at", "flash_time": "tested_at", "measured_at": "tested_at",
    "measure_time": "tested_at", "measurement_at": "tested_at",
    "recorded_at": "tested_at", "timestamp": "tested_at", "time": "tested_at",
    "datetime": "tested_at", "occurred_at": "tested_at",
    "试闪时间": "tested_at", "试闪时刻": "tested_at", "试闪时点": "tested_at",
    "测试时间": "tested_at", "检测时间": "tested_at", "测量时间": "tested_at",
    "采集时间": "tested_at", "登记时间": "tested_at", "时间": "tested_at",
    "period": "tested_at", "time_slot": "tested_at", "timeslot": "tested_at",
    "slot": "tested_at", "window": "tested_at", "time_window": "tested_at",
    "time_range": "tested_at", "range": "tested_at", "session": "tested_at",
    "shift": "tested_at", "试闪时段": "tested_at", "时段": "tested_at",
    "时间段": "tested_at", "班次": "tested_at", "档期": "tested_at",
}
HEADER_ALIASES = {}
HEADER_ALIASES.update({key.lower(): value for key, value in INSTRUMENT_HEADER_ALIASES.items()})
HEADER_ALIASES.update({key.lower(): value for key, value in TIME_HEADER_ALIASES.items()})
# 中文别名保持原样（中文没有大小写问题）。
HEADER_ALIASES.update(INSTRUMENT_HEADER_ALIASES)
HEADER_ALIASES.update(TIME_HEADER_ALIASES)


def _resolve_headers(fieldnames, columns):
    """把实际表头解析到规范键；返回 [(raw_header, canonical_key)] 或抛出 ValueError。"""
    canonical = [field["key"] for field in columns]
    if fieldnames == canonical:
        return [(name, name) for name in fieldnames]
    if list(fieldnames) == list(CORE_KEYS):
        return [(name, name) for name in fieldnames]

    resolved = []
    seen = set()
    for raw in fieldnames:
        header = (raw or "").strip()
        if header in CORE_KEYS or header in canonical:
            key = header
        else:
            key = HEADER_ALIASES.get(header.lower()) or HEADER_ALIASES.get(header)
            if key is None:
                # 模糊兜底：表头里同时出现仪器/设备语义或时间/时段语义。
                lowered = header.lower()
                if any(token in lowered for token in ("instrument", "device", "meter", "tester")) \
                        or any(token in header for token in ("试闪仪", "仪器", "设备", "仪表")):
                    key = "instrument"
                elif any(token in lowered for token in ("time", "at", "date", "slot", "window", "period")) \
                        or any(token in header for token in ("时间", "时段", "时刻", "日期", "班次")):
                    key = "tested_at"
        if key is None:
            raise ValueError(
                f"CSV 表头包含无法识别的列「{header}」。标准表头应按此顺序填写：{', '.join(canonical)}"
            )
        if key in seen:
            raise ValueError(f"CSV 表头中列「{header}」与已识别的同语义列重复。")
        seen.add(key)
        resolved.append((raw, key))

    missing_core = [key for key in CORE_KEYS if key not in seen]
    if missing_core:
        raise ValueError(f"CSV 缺少必需列：{', '.join(missing_core)}。标准表头：{', '.join(canonical)}")
    return resolved


def parse_csv(contents, columns):
    keys = [field["key"] for field in columns]
    definitions = {field["key"]: field for field in columns}
    try:
        reader = csv.DictReader(io.StringIO(contents.lstrip("﻿"), newline=""), strict=True)
        if reader.fieldnames is None:
            raise ValueError("CSV 缺少表头。")
        resolved = _resolve_headers(reader.fieldnames, columns)
        canonical_present = {key for _, key in resolved}
        rows = []
        seen = set()
        for line, record in enumerate(reader, start=2):
            if len(rows) == 5000:
                raise ValueError("每份数据最多 5,000 条。")
            if None in record or None in record.values():
                raise ValueError(f"第 {line} 行列数与表头不符。")
            row = {}
            for raw_header, key in resolved:
                field = definitions.get(key) or {
                    "key": key, "label": key, "type": "text", "optional": True,
                    "choices": None, "min": None, "max": None,
                }
                row[key] = coerce(record[raw_header], field, line)
            # 规范扩展列缺失时补 None，保证下游行结构一致。
            for optional_key in ("instrument", "tested_at"):
                row.setdefault(optional_key, None)
            sample = row["sample_id"]
            if sample in seen:
                raise ValueError(f"第 {line} 行样本编号重复：{sample}")
            seen.add(sample)
            rows.append(row)
    except csv.Error as exc:
        raise ValueError(f"CSV 格式错误：{exc}") from exc
    if not rows:
        raise ValueError("CSV 至少需要一条记录。")
    return rows


def coerce(value, field, line):
    label = f"第 {line} 行「{field['label']}」"
    if value is None:
        value = ""
    if not value:
        if field.get("optional"):
            return None
        raise ValueError(f"{label}不能为空。")
    if field["type"] == "text":
        if len(value) > 120:
            raise ValueError(f"{label}最多 120 字符。")
        if field.get("choices") and value not in field["choices"]:
            raise ValueError(f"{label}应为 {' / '.join(field['choices'])}。")
        return value
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{label}应为数字。") from exc
    if not math.isfinite(number) or number < field.get("min", -math.inf) or number > field.get("max", math.inf):
        raise ValueError(f"{label}超出允许范围。")
    return 0.0 if number == 0 else number


def digest(rows):
    payload = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def spreadsheet_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def render_csv(rows, keys, protect=False):
    target = io.StringIO(newline="")
    writer = csv.DictWriter(target, keys)
    writer.writeheader()
    for row in rows:
        writer.writerow({
            key: spreadsheet_safe(row.get(key, "")) if protect else row.get(key, "")
            for key in keys
        })
    return target.getvalue()
