import pytest

from queuesystem.core.elo import expected_score, rating_change
from queuesystem.core.teams import BRUTE_FORCE_LIMIT, balance_teams, rating_gap
from queuesystem.utils.ratelimit import RateLimiter

# ---------- Elo ----------

def test_even_match_is_fifty_fifty():
    assert expected_score(1000, 1000) == pytest.approx(0.5)


def test_upset_moves_more_points_than_expected_win():
    upset = rating_change([900, 900], [1100, 1100])
    expected_win = rating_change([1100, 1100], [900, 900])
    assert upset > expected_win


def test_win_is_always_worth_at_least_one_point():
    assert rating_change([3000], [0]) >= 1


def test_rating_change_rejects_empty_team():
    with pytest.raises(ValueError):
        rating_change([], [1000])


# ---------- team balancing ----------

def test_teams_are_correct_size_and_use_everyone():
    ratings = {i: 1000 + i * 10 for i in range(10)}
    a, b = balance_teams(ratings)
    assert len(a) == len(b) == 5
    assert set(a) | set(b) == set(ratings)
    assert not set(a) & set(b)


def test_finds_perfect_split_when_one_exists():
    ratings = {1: 1500, 2: 1500, 3: 1000, 4: 1000}
    a, b = balance_teams(ratings)
    assert rating_gap(a, b, ratings) == 0


def test_does_not_stack_best_players_together():
    ratings = {1: 2000, 2: 1900, 3: 1000, 4: 900}
    a, b = balance_teams(ratings)
    assert not ({1, 2} <= set(a) or {1, 2} <= set(b))


def test_balancing_is_deterministic():
    ratings = {i: 1000 for i in range(8)}
    assert balance_teams(ratings) == balance_teams(dict(reversed(list(ratings.items()))))


def test_large_lobby_uses_snake_draft():
    n = BRUTE_FORCE_LIMIT + 2
    ratings = {i: 1000 + i for i in range(n)}
    a, b = balance_teams(ratings)
    assert len(a) == len(b) == n // 2


@pytest.mark.parametrize("ratings", [{}, {1: 1000}, {1: 1000, 2: 1000, 3: 1000}])
def test_rejects_odd_or_tiny_lobbies(ratings):
    with pytest.raises(ValueError):
        balance_teams(ratings)


# ---------- rate limiting ----------

class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_rate_limiter_blocks_then_recovers():
    clock = FakeClock()
    limiter = RateLimiter(max_actions=3, per_seconds=10, clock=clock)
    assert [limiter.check(1) for _ in range(3)] == [0, 0, 0]
    assert limiter.check(1) > 0          # 4th click inside the window is blocked
    assert limiter.check(2) == 0         # other users aren't affected
    clock.now = 10.0
    assert limiter.check(1) == 0         # window has passed
