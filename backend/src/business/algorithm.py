import numpy as np

from .diffusion import HealthyGraph
from .recordings import DISPLAY, SIGNALS, matrix, partition


def analyze(rows, parameter):
    reference, calibration, pending = partition(rows)
    graph = HealthyGraph(matrix(reference))
    calibration_score, _ = graph.score(matrix(calibration))
    threshold = float(np.quantile(calibration_score, parameter, method="higher"))
    scores, leads = graph.score(matrix(pending))
    output = [dict(sample_id=row["sample_id"], pack=row["pack"], channel=row["channel"],
                   score=round(float(score), 5), lead=DISPLAY[SIGNALS[lead]],
                   decision="复试" if score > threshold else "可领用")
              for row, score, lead in zip(pending, scores, leads)]
    return dict(rows=output, threshold=round(threshold, 5),
                summary=f"已对 {len(output)} 个待发通道生成复试建议。",
                metrics=[dict(label="健康校准阈值", value=round(threshold, 5)),
                         dict(label="健康校准超阈率", value=round(float(np.mean(calibration_score > threshold)), 5)),
                         dict(label="待发复试通道", value=sum(row["decision"] == "复试" for row in output))],
                notes=["参考图冻结后统一为健康校准包和待发包出分。", "主偏离量用于定位复测项目。"])
