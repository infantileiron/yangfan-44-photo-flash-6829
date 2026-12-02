from datetime import datetime, timedelta
from random import Random

from .recordings import SIGNALS


def entry(identifier, use, pack, channel, values, instrument=None, tested_at=None):
    row = dict(sample_id=identifier, split=use, pack=pack, channel=channel,
               **{key: round(value, 4) for key, value in zip(SIGNALS, values)})
    # 试闪仪与试闪时段是撤回口径的来源坐标；旧数据缺这两列时按来源待核对处理。
    row["instrument"] = instrument
    row["tested_at"] = tested_at
    return row


def _ts(base: datetime, offset_minutes: int) -> str:
    return (base + timedelta(minutes=offset_minutes)).strftime("%Y-%m-%d %H:%M:%S")


def demo_rows():
    rng = Random(441129)
    rows = []
    day = datetime(2026, 11, 29, 8, 0, 0)
    reference_instruments = ("SY-01", "SY-02", "SY-03", "SY-04")
    calibration_instruments = ("SY-02", "SY-03", "SY-05")
    for use, prefix, count in (("建图", "R", 132), ("校准", "C", 81)):
        for i in range(count):
            load = rng.gauss(0, 1)
            pulse = rng.gauss(0, 1)
            values = (1.1 + .12*load + rng.gauss(0, .04),
                      5.5 + .66*load + rng.gauss(0, .2),
                      100 - 4.*load + rng.gauss(0, 1.1),
                      420 + 45*pulse + rng.gauss(0, 10))
            if use == "建图":
                instrument = reference_instruments[i % len(reference_instruments)]
                tested_at = _ts(day, i * 6)
            else:
                instrument = calibration_instruments[i % len(calibration_instruments)]
                tested_at = _ts(day + timedelta(minutes=30), i * 9)
            rows.append(entry(f"SA-{prefix}{i+1:03d}", use, f"{prefix}-{i//3+1:02d}",
                              str(i % 3 + 1), values, instrument, tested_at))
    pending = (
        ("A-37", "1", (1.8, 9.5, 78, 412), "SY-03", "2026-11-29 14:02:00"),
        ("A-37", "2", (1.15, 8.2, 110, 418), "SY-03", "2026-11-29 14:06:00"),
        ("A-37", "3", (1.11, 5.51, 100, 428), "SY-03", "2026-11-29 14:10:00"),
        ("A-42", "1", (1.11, 5.5, 99, 735), "SY-04", "2026-11-29 15:04:00"),
        ("A-42", "2", (1.04, 5.14, 102, 406), "SY-01", "2026-11-29 15:09:00"),
        ("A-51", "1", (1.09, 5.63, 100, 444), "SY-02", "2026-11-29 16:01:00"),
    )
    for i, (pack, channel, values, instrument, tested_at) in enumerate(pending, 1):
        rows.append(entry(f"SA-P{i:02d}", "待发", pack, channel, values, instrument, tested_at))
    return rows
