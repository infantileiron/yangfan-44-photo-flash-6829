from .dispatch import group_dispatch


def project_handoff(result, approved):
    return dict(rows=result["rows"], threshold=result["threshold"],
                packs=group_dispatch(result["rows"], approved))
