"""Split a full queue into two teams that are as evenly rated as possible."""

from __future__ import annotations

from itertools import combinations

# Above this many players, checking every split gets slow, so we fall back
# to a greedy "snake draft". 16 players = 6,435 splits, which is still instant.
BRUTE_FORCE_LIMIT = 16


def balance_teams(ratings: dict[int, int]) -> tuple[list[int], list[int]]:
    """Return (team_a, team_b) as lists of user IDs.

    `ratings` maps user ID -> rating and must have an even number of players.
    Ties are broken deterministically so the same queue always gives the same
    teams (useful for tests and for players who suspect the bot is rigged).
    """
    players = sorted(ratings, key=lambda uid: (-ratings[uid], uid))
    if len(players) < 2 or len(players) % 2:
        raise ValueError("need an even number of players (at least 2)")

    if len(players) <= BRUTE_FORCE_LIMIT:
        return _best_split(players, ratings)
    return _snake_draft(players)


def _best_split(players: list[int], ratings: dict[int, int]) -> tuple[list[int], list[int]]:
    total = sum(ratings[p] for p in players)
    half = len(players) // 2
    anchor, rest = players[0], players[1:]

    best_a: list[int] | None = None
    best_diff = float("inf")
    # Always putting the top player in team A halves the work, because
    # swapping the two teams over gives the same split.
    for combo in combinations(rest, half - 1):
        team_a = [anchor, *combo]
        diff = abs(total - 2 * sum(ratings[p] for p in team_a))
        if diff < best_diff:
            best_a, best_diff = team_a, diff
            if diff == 0:
                break

    if best_a is None:  # can't happen with an even lobby of 2+, but never trust it silently
        raise RuntimeError("no valid split found")
    in_a = set(best_a)
    return best_a, [p for p in players if p not in in_a]


def _snake_draft(players: list[int]) -> tuple[list[int], list[int]]:
    """A, B, B, A, A, B, B, A ... over players sorted best to worst."""
    team_a: list[int] = []
    team_b: list[int] = []
    for i, player in enumerate(players):
        (team_a if i % 4 in (0, 3) else team_b).append(player)
    return team_a, team_b


def rating_gap(team_a: list[int], team_b: list[int], ratings: dict[int, int]) -> int:
    """Difference in total rating between the two teams."""
    return abs(sum(ratings[p] for p in team_a) - sum(ratings[p] for p in team_b))
