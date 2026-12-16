from itertools import permutations
from uuid import UUID, uuid4

import pytest

from rag.domain.fusion import ReciprocalRankFusion
from rag.domain.search_types import Candidate

A, B, C = (uuid4() for _ in range(3))


def ranking(*ids: UUID) -> list[Candidate]:
    return [Candidate(chunk_id=item, rank=rank) for rank, item in enumerate(ids, start=1)]


def test_two_good_places_beat_one_first_place() -> None:
    best, second = ReciprocalRankFusion().fuse({"vector": ranking(A, B), "keyword": ranking(B)})
    assert (best.chunk_id, best.ranks) == (B, {"vector": 2, "keyword": 1})
    assert best.score == pytest.approx(1 / 62 + 1 / 61)
    assert second.chunk_id == A
    assert second.score == pytest.approx(1 / 61)


def test_ties_are_ordered_the_same_way_every_time() -> None:
    orders = {
        tuple(item.chunk_id for item in ReciprocalRankFusion().fuse(dict(rankings)))
        for rankings in permutations([("x", ranking(A)), ("y", ranking(B)), ("z", ranking(C))])
    }
    assert len(orders) == 1


def test_weight_changes_the_influence_of_a_list() -> None:
    fusion = ReciprocalRankFusion(weights={"keyword": 0.1})
    assert fusion.fuse({"keyword": ranking(A), "vector": ranking(B)})[0].chunk_id == B


def test_weight_zero_leaves_a_list_out() -> None:
    fusion = ReciprocalRankFusion(weights={"keyword": 0})
    assert [item.chunk_id for item in fusion.fuse({"keyword": ranking(A)})] == []


def test_nothing_found() -> None:
    assert ReciprocalRankFusion().fuse({"vector": []}) == []
