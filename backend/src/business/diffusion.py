import numpy as np
from scipy.spatial.distance import cdist
from sklearn.preprocessing import RobustScaler

NEIGHBORS = 9


class HealthyGraph:
    def __init__(self, reference):
        self.scaler = RobustScaler().fit(reference)
        self.reference = self.scaler.transform(reference)
        distances = cdist(self.reference, self.reference, metric="sqeuclidean")
        np.fill_diagonal(distances, np.inf)
        indices = np.argsort(distances, axis=1, kind="stable")[:, :NEIGHBORS]
        edge_distance = np.take_along_axis(distances, indices, axis=1)
        positive = edge_distance[edge_distance > 0]
        if not positive.size:
            raise ValueError("参考图缺少变化，无法估计近邻带宽。")
        self.bandwidth = float(np.median(positive))
        weights = np.zeros_like(distances)
        np.put_along_axis(weights, indices, np.exp(-edge_distance / (2 * self.bandwidth)), axis=1)
        weights = np.maximum(weights, weights.T)
        degree = weights.sum(axis=1)
        if (degree <= 0).any():
            raise ValueError("参考图存在数值上孤立的节点。")
        transition = weights / degree[:, None]
        density = degree / degree.max()
        self.diffused_density = transition @ (transition @ density)

    def score(self, values):
        query = self.scaler.transform(np.atleast_2d(values))
        distances = cdist(query, self.reference, metric="sqeuclidean")
        nearest = np.argsort(distances, axis=1, kind="stable")[:, :NEIGHBORS]
        chosen = np.take_along_axis(distances, nearest, axis=1)
        logits = -chosen / (2 * self.bandwidth)
        stabilized = np.exp(logits - logits[:, :1])
        weights = stabilized / stabilized.sum(axis=1)[:, None]
        neighborhood = (weights * self.diffused_density[nearest]).sum(axis=1)
        log_ingress = logits[:, 0] + np.log(stabilized.mean(axis=1))
        scores = -(log_ingress + np.log(neighborhood))
        local_center = np.einsum("nk,nkf->nf", weights, self.reference[nearest])
        dimensions = np.abs(query - local_center).argmax(axis=1)
        return scores, dimensions
