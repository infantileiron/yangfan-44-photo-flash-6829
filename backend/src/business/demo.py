from random import Random

from .recordings import SIGNALS


def entry(identifier, use, pack, channel, values):
    return dict(sample_id=identifier, split=use, pack=pack, channel=channel,
                **{key: round(value, 4) for key, value in zip(SIGNALS, values)})


def demo_rows():
    rng = Random(441129)
    rows = []
    for use, prefix, count in (("建图", "R", 132), ("校准", "C", 81)):
        for i in range(count):
            load = rng.gauss(0, 1)
            pulse = rng.gauss(0, 1)
            values = (1.1 + .12*load + rng.gauss(0, .04),
                      5.5 + .66*load + rng.gauss(0, .2),
                      100 - 4.*load + rng.gauss(0, 1.1),
                      420 + 45*pulse + rng.gauss(0, 10))
            rows.append(entry(f"SA-{prefix}{i+1:03d}", use, f"{prefix}-{i//3+1:02d}", str(i%3+1), values))
    pending = (("A-37", "1", (1.8, 9.5, 78, 412)), ("A-37", "2", (1.15, 8.2, 110, 418)),
               ("A-37", "3", (1.11, 5.51, 100, 428)), ("A-42", "1", (1.11, 5.5, 99, 735)),
               ("A-42", "2", (1.04, 5.14, 102, 406)), ("A-51", "1", (1.09, 5.63, 100, 444)))
    for i, (pack, channel, values) in enumerate(pending, 1):
        rows.append(entry(f"SA-P{i:02d}", "待发", pack, channel, values))
    return rows
