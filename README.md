# QueueSystem

[![CI](https://github.com/Moh-004/QueueSystem/actions/workflows/ci.yml/badge.svg)](https://github.com/Moh-004/QueueSystem/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Moh-004/QueueSystem/actions/workflows/codeql.yml/badge.svg)](https://github.com/Moh-004/QueueSystem/actions/workflows/codeql.yml)

A Discord bot for running matchmaking queues on a game server, similar to NeatQueue.

Players join a queue with a button. When it's full, the bot splits everyone into two teams with
roughly equal ratings. After the game, the players vote on who won, and ratings update using Elo.

I wanted to see how hard it would be to make a queue bot that players can't easily cheat. Most
queue bots let any one player report the result, so this one needs a majority of the lobby to
agree. It also blocks button spam and queue-dodging, and logs admin actions. The full list is in
[SECURITY.md](SECURITY.md).

## Features

- Queue panels with Join / Leave buttons (1v1 up to 8v8)
- Team balancing: tries every possible split (up to 16 players) and picks the closest one
- Results decided by majority vote of the players in the match
- Elo ratings, `/leaderboard` and `/stats`
- Rate limiting on buttons (5 clicks per 10 seconds per user)
- You can't be in two queues at once, or re-queue before your last match is finished
- Admin commands to override or cancel a match, all recorded in an audit log (`/audit`)
- Everything is stored in SQLite, so queues and buttons still work after a restart

## Commands

| Command | Who | What it does |
| --- | --- | --- |
| `/queue create` | Admin | Posts a queue panel in the current channel |
| `/queue delete` | Admin | Deletes the queue in the current channel |
| `/queue kick` | Admin | Removes someone from the queue |
| `/match override` | Admin | Sets the winner of a disputed match |
| `/match cancel` | Admin | Cancels a match without changing ratings |
| `/audit` | Admin | Shows recent admin and match actions |
| `/leaderboard` | Anyone | Top 10 players |
| `/stats` | Anyone | Rating, wins/losses and win rate |

## Project layout

```
queuesystem/
├── bot.py            bot setup and command syncing
├── db.py             SQLite tables and helpers
├── core/
│   ├── service.py    queue, match and voting logic (no Discord code)
│   ├── teams.py      team balancing
│   └── elo.py        rating calculation
├── cogs/             slash commands and buttons
└── utils/
    ├── ratelimit.py  per-user rate limiter
    └── embeds.py     message formatting
```

The queue and match logic is kept separate from the Discord code, so it can be tested
against an in-memory database without running the bot.

## Running it

1. Create an application in the [Discord Developer Portal](https://discord.com/developers/applications),
   add a bot and copy the token.
2. Invite it to your server with the `bot` and `applications.commands` scopes.
3. Then:

```bash
git clone https://github.com/Moh-004/QueueSystem.git
cd QueueSystem
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env             # put your bot token in .env
python -m queuesystem
```

4. In Discord: `/queue create name:Ranked team_size:5`

## Tests

```bash
pytest -v
ruff check .
bandit -r queuesystem -c pyproject.toml
```

The tests cover the Elo maths, team balancing, the rate limiter, voting rules, input cleaning,
and a race condition test where 10 people join a 4-player queue at the same time.

GitHub Actions runs the tests, Bandit, CodeQL, pip-audit and Gitleaks on every push.

## What I learned

<!-- TODO: write this yourself -->

## To do

- [ ] Captain draft mode
- [ ] Separate ratings per queue
- [ ] Map voting
- [ ] Docker setup

## License

MIT
