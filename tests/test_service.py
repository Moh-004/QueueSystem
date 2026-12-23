"""Queue and match rules, run against a real in-memory SQLite database."""

import asyncio

import pytest
import pytest_asyncio

from queuesystem.core.service import JoinStatus, QueueService, VoteStatus, clean_queue_name
from queuesystem.db import Database

GUILD, CHANNEL, OTHER_CHANNEL, ADMIN = 1, 100, 200, 999


@pytest_asyncio.fixture
async def service():
    db = Database(":memory:")
    await db.connect()
    svc = QueueService(db)
    await svc.create_queue(GUILD, CHANNEL, "Ranked", team_size=2, actor_id=ADMIN)
    yield svc
    await db.close()


async def fill(service, players, channel=CHANNEL):
    result = None
    for p in players:
        result = await service.join(GUILD, channel, p)
    return result


# ---------- queue ----------

async def test_join_and_leave(service):
    assert (await service.join(GUILD, CHANNEL, 1)).status is JoinStatus.JOINED
    assert (await service.join(GUILD, CHANNEL, 1)).status is JoinStatus.ALREADY_IN
    assert await service.leave(CHANNEL, 1)
    assert not await service.leave(CHANNEL, 1)


async def test_full_queue_starts_balanced_match_and_clears(service):
    result = await fill(service, [1, 2, 3, 4])
    assert result.status is JoinStatus.MATCH_STARTED
    assert sorted(result.match.players) == [1, 2, 3, 4]
    assert await service.members(CHANNEL) == []


async def test_cannot_join_two_queues_at_once(service):
    await service.create_queue(GUILD, OTHER_CHANNEL, "Casual", 2, ADMIN)
    await service.join(GUILD, CHANNEL, 1)
    assert (await service.join(GUILD, OTHER_CHANNEL, 1)).status is JoinStatus.IN_OTHER_QUEUE


async def test_cannot_requeue_while_match_is_open(service):
    await fill(service, [1, 2, 3, 4])
    assert (await service.join(GUILD, CHANNEL, 1)).status is JoinStatus.IN_OPEN_MATCH


async def test_queue_from_another_server_is_rejected(service):
    assert (await service.join(GUILD + 1, CHANNEL, 1)).status is JoinStatus.NO_QUEUE


async def test_simultaneous_joins_never_overfill(service):
    # 10 people mash Join on a 4-player queue at the same moment.
    results = await asyncio.gather(*(service.join(GUILD, CHANNEL, p) for p in range(1, 11)))
    started = [r for r in results if r.status is JoinStatus.MATCH_STARTED]
    assert len(started) == 2                       # 8 players -> exactly 2 matches
    assert all(len(r.match.players) == 4 for r in started)


# ---------- voting ----------

async def test_single_player_cannot_decide_result(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    result = await service.vote(match.id, match.team_a[0], "a")
    assert result.status is VoteStatus.RECORDED
    assert result.needed == 3


async def test_majority_vote_finishes_match_and_updates_ratings(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    voters = match.team_a + match.team_b[:1]
    result = None
    for v in voters:
        result = await service.vote(match.id, v, "a")
    assert result.status is VoteStatus.FINISHED
    assert result.match.winner == "a"

    winner = await service.player(GUILD, match.team_a[0])
    loser = await service.player(GUILD, match.team_b[0])
    assert winner["rating"] > 1000 and winner["wins"] == 1
    assert loser["rating"] < 1000 and loser["losses"] == 1


async def test_outsider_cannot_vote(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    assert (await service.vote(match.id, 42, "a")).status is VoteStatus.NOT_A_PLAYER


async def test_changing_vote_replaces_old_one(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    p = match.players[0]
    await service.vote(match.id, p, "a")
    result = await service.vote(match.id, p, "b")
    assert result.tally["a"] == 0 and result.tally["b"] == 1


async def test_cancel_vote_leaves_ratings_alone(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    for p in match.players[:3]:
        result = await service.vote(match.id, p, "cancel")
    assert result.status is VoteStatus.CANCELLED
    assert (await service.player(GUILD, 1))["rating"] == 1000


async def test_closed_match_rejects_votes(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    await service.cancel(GUILD, match.id, ADMIN)
    assert (await service.vote(match.id, match.players[0], "a")).status is VoteStatus.MATCH_CLOSED


async def test_invalid_vote_value_is_rejected(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    with pytest.raises(ValueError):
        await service.vote(match.id, match.players[0], "'; DROP TABLE players; --")


# ---------- admin + audit ----------

async def test_admin_override_is_audited(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    done = await service.force_result(GUILD, match.id, "b", ADMIN)
    assert done.winner == "b"
    log = await service.recent_audit(GUILD)
    assert any(r["action"] == "match.finish" and r["actor_id"] == ADMIN for r in log)


async def test_admin_cannot_touch_another_servers_match(service):
    match = (await fill(service, [1, 2, 3, 4])).match
    assert await service.force_result(GUILD + 1, match.id, "a", ADMIN) is None


# ---------- input cleaning ----------

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Ranked 5v5  ", "Ranked 5v5"),
        ("@everyone queue", "everyone queue"),
        ("x" * 100, "x" * 32),
        ("bad\x00name", "badname"),
    ],
)
def test_queue_names_are_cleaned(raw, expected):
    assert clean_queue_name(raw) == expected


def test_empty_queue_name_rejected():
    with pytest.raises(ValueError):
        clean_queue_name("   ")
