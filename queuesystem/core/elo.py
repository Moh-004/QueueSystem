"""Elo rating maths for team-vs-team matches.

Each team is treated as a single "player" whose rating is the average of its
members. Every player on a team gets the same rating change, so it stays
easy to explain to a server's players.
"""

from __future__ import annotations

from statistics import mean

DEFAULT_RATING = 1000
DEFAULT_K = 32


def expected_score(rating_a: float, rating_b: float) -> float:
    """Probability (0-1) that a side rated `rating_a` beats one rated `rating_b`."""
    return 1 / (1 + 10 ** ((rating_b - rating_a) / 400))


def rating_change(
    winner_ratings: list[int],
    loser_ratings: list[int],
    k: int = DEFAULT_K,
) -> int:
    """Return how many points each winner gains (and each loser loses).

    An upset (lower-rated team winning) moves more points than an expected win.
    The result is always at least 1 so a win is never worth nothing.
    """
    if not winner_ratings or not loser_ratings:
        raise ValueError("both teams need at least one player")
    if k <= 0:
        raise ValueError("k must be positive")

    expected = expected_score(mean(winner_ratings), mean(loser_ratings))
    return max(1, round(k * (1 - expected)))
