"""One number from what the judge found. The judge lists; this counts."""


def judge_score(stated: int, missing: int, contradicted: int, unsupported: int) -> float:
    """A contradicted fact counts twice: the right one is absent and a wrong one is there."""
    total = 2 * stated + missing + 2 * contradicted + unsupported
    if total == 0:
        raise ValueError("there is nothing to score")
    return 2 * stated / total
