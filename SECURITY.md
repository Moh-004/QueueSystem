# Security Policy

## Reporting a vulnerability

Please **don't** open a public issue for security problems. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) instead, and
I'll reply within 7 days.

## Threat model

This bot runs on community Discord servers, where the people most likely to
attack it are the server's own players. They might try to fake wins for
rating, disrupt queues, or gain admin powers. The table shows how the bot handles each threat.

| Threat | Mitigation |
| --- | --- |
| One player reports a fake win | Results need a **majority vote** from the match's players; outsiders can't vote |
| Admin abuses overrides | Every override, cancel, kick and queue change is written to an **audit log** (`/audit`) |
| Button spam / flooding | Per-user **sliding-window rate limit** (5 actions per 10s) |
| Race condition on the last queue slot | All writes are serialised with a lock; a test fires 10 simultaneous joins |
| Queue-hopping / dodging | Players can't be in two queues, or re-queue during an unfinished match |
| SQL injection | Every query is parameterised; vote values are allow-listed |
| Forged button IDs | Vote button IDs are parsed with a strict regex (digits + fixed choices only) |
| Mass-ping abuse | Bot-wide `AllowedMentions.none()`; queue names have `@` stripped |
| Cross-server tampering | Every admin action checks the match/queue belongs to the caller's server |
| Leaked bot token | Token loaded from `.env` (git-ignored); Gitleaks scans every push |
| Over-privileged bot | Only default intents: no message-content or member-list access |
| Vulnerable dependencies | Dependabot, `pip-audit` and CodeQL run in CI |
