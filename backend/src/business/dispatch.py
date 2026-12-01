from collections import defaultdict


def group_dispatch(rows, approved):
    packs = defaultdict(lambda: dict(count=0, retest=[], signed_channels=[]))
    for row in rows:
        group = packs[row["pack"]]
        group["count"] += 1
        if row["decision"] == "复试":
            group["retest"].append(row["channel"])
            if row["sample_id"] in approved:
                group["signed_channels"].append(row["channel"])
    for group in packs.values():
        group["dispatch"] = ("整包留仓" if len(group["retest"]) > 1 else
                             "单路复试" if group["retest"] else "领用待登记")
    return dict(packs)
