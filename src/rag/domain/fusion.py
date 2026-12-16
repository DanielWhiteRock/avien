"""Combine several rankings by position, not by score: their scores have no common scale."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from uuid import UUID

from rag.domain.search_types import Candidate, ScoredChunk


class ReciprocalRankFusion:
    def __init__(self, k: int = 60, weights: Mapping[str, float] | None = None) -> None:
        self.k = k
        self.weights = dict(weights or {})

    def fuse(self, rankings: Mapping[str, Sequence[Candidate]]) -> list[ScoredChunk]:
        scores: defaultdict[UUID, float] = defaultdict(float)
        ranks: defaultdict[UUID, dict[str, int]] = defaultdict(dict)
        for name in sorted(rankings):  # a fixed order, so that sums round the same way
            weight = self.weights.get(name, 1.0)
            if weight == 0:
                continue
            for candidate in rankings[name]:
                scores[candidate.chunk_id] += weight / (self.k + candidate.rank)
                ranks[candidate.chunk_id][name] = candidate.rank
        fused = [
            ScoredChunk(chunk_id=key, score=score, ranks=ranks[key])
            for key, score in scores.items()
        ]
        return sorted(fused, key=lambda item: (-item.score, item.chunk_id))
