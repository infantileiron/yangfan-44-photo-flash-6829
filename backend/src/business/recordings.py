import numpy as np

SIGNALS = ("recycle", "drop", "output", "pulse")
DISPLAY = {"recycle": "回电时间", "drop": "瞬时压降", "output": "相对光量", "pulse": "脉宽"}

MIN_REFERENCE = 24
MIN_CALIBRATION = 20


class InsufficientSamples(ValueError):
    """撤回后剩余健康读数不足以重建参考图或独立校准线。"""


def partition(rows):
    by_use = {key: [] for key in ("建图", "校准", "待发")}
    pack_uses = {}
    channel_keys = set()
    for row in sorted(rows, key=lambda row: row["sample_id"]):
        pack, use = row["pack"], row["split"]
        if pack_uses.setdefault(pack, use) != use:
            raise ValueError(f"功率包 {pack} 同时出现在几个用途。")
        pair = (pack, row["channel"])
        if pair in channel_keys:
            raise ValueError(f"功率包和通道 {pair} 重复。")
        channel_keys.add(pair)
        by_use[use].append(row)
    # 建图与校准始终按包隔离：同一功率包不得跨用途（上面的 pack_uses 已强制）。
    if len(by_use["建图"]) < MIN_REFERENCE or len(by_use["校准"]) < MIN_CALIBRATION or not by_use["待发"]:
        raise InsufficientSamples(
            f"剩余健康读数样本不足：至少需要 {MIN_REFERENCE} 条建图、"
            f"{MIN_CALIBRATION} 条独立校准及一条待发通道；"
            f"当前建图 {len(by_use['建图'])} 条、校准 {len(by_use['校准'])} 条、"
            f"待发 {len(by_use['待发'])} 条，请补测后再算（标待复测）。"
        )
    if len(by_use["建图"]) > 800:
        raise ValueError("单次参考图最多输入 800 个节点。")
    return tuple(by_use.values())


def matrix(rows):
    return np.array([[row[key] for key in SIGNALS] for row in rows], dtype=float)
