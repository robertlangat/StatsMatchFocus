# Data providers

The backend reaches sports data only through `SportsDataProvider` (`backend/app/providers/base.py`). The interface covers fixtures, results, live snapshots (match + events), match detail (statistics, lineups, highlights), commentary, standings, leaders, teams, squads, players, search, news and webhooks. Two implementations ship:

| Provider | Setting | Purpose |
|---|---|---|
| `DemoProvider` | `PROVIDER=demo` | Deterministic, fictional data for all six sports plus scripted live sequences. Every record is flagged `is_demo`. Production mode refuses this provider. |
| `ApiSportsProvider` | `PROVIDER=api_sports` | Production adapter for API-Sports (https://api-sports.io). |

## Why API-Sports for production

These figures were checked on 6 December 2026. Confirm current terms before you subscribe.

| | API-Sports | Sportradar |
|---|---|---|
| Sports | Football, NFL/American football, basketball, hockey (plus others). **No tennis or cricket.** | All six, including CFL (Global American Football API) |
| Pricing | Free: 100 requests/day per API. Paid from about $19/month (football Pro, 7,500/day); Ultra 75,000/day; Mega 150,000/day. Basketball Pro about $10/month. | Not published; enterprise contracts. 30-day self-serve trial. |
| Live delivery | REST polling only | REST, plus push feeds (an add-on that is not in the self-serve trial) |
| Credentials | One key (`x-apisports-key`) for every API on the account | One key per product |
| Fit for this project | Works on a free key in development, and costs little for one operator | Best coverage, but needs a sales contract |

API-Sports covers four of the six sports at a price a single developer can pay, and one key unlocks all four. The interface keeps the door open for an upgrade: tennis, cricket, CFL and push delivery need a second adapter (Sportradar is the obvious choice). Until then, those sports show as unavailable in production instead of as empty.

## What each sport gets in production (API-Sports)

`GET /v1/meta` returns this matrix at runtime, and the app shows it on the Explore screen.

| Feature | Football | American football | Basketball | Ice hockey | Tennis | Cricket |
|---|---|---|---|---|---|---|
| Fixtures, live scores, results | ✓ | ✓ | ✓ | ✓ | – | – |
| Period breakdown | Halves, ET, penalties | Quarters + OT | Quarters + OT | Periods, OT, SO | – | – |
| Event timeline | Goals, cards, subs, VAR | Scoring plays (TD, FG, PAT, 2PT, safety) | – | Goals | – | – |
| Lineups and formations | ✓ | – | – | – | – | – |
| Match statistics | ✓ | Partial (team totals) | Partial | – | – | – |
| Standings | ✓ | ✓ | ✓ | ✓ | – | – |
| Leaders | Top scorers, assists | – | – | – | – | – |
| Squads / player season stats | ✓ | Partial | Partial | Partial | – | – |
| Match-by-match player figures | – (one request per fixture; quota) | – | – | – | – | – |
| Licensed commentary / audio | – | – | – | – | – | – |
| Highlights | – | – | – | – | – | – |
| Webhooks | – (polling) | – | – | – | – | – |

When there's no licensed commentary, the Commentary tab shows factual updates derived from official events, labelled "Derived from official match events". When a feature is missing, the app says "Unavailable". It never shows a zero or an empty list in its place.

**Known data caveat:** API-Football reports some zero-valued statistics (for example red cards) as `null`. The adapter maps `null` to "Unavailable", which is the safe reading. Confirm with live data, and add an explicit `null → 0` rule per stat only if the provider documents it.

## Competitions and quota

`backend/config/coverage.json` lists the competitions to poll: the Premier League, FA Cup, UEFA Champions League, LaLiga, Bundesliga, Serie A, Primeira Liga, Eredivisie, the NFL, NBA and NHL. The World Cup and AFCON are included but disabled. The league IDs come from API-Sports documentation; **confirm each one with `GET /leagues` on your key**. CFL is not listed: check whether your API-Sports account offers it, or use Sportradar.

The backend is designed to call the provider as little as possible:

- **Shared cache with single-flight.** All users read through `ProviderGateway`. When many users ask for the same match at once, the provider sees one request per TTL window. TTLs: live 15 s, today's fixtures 60 s, upcoming 10 min, past 1 h, reference data 6 h.
- **One live call per sport per poll.** Football live data comes from a single `fixtures?live=<ids>` call that includes events. American football and hockey fetch events only when a game's score or status changes.
- **Budget guard.** `QuotaGuard` enforces `API_SPORTS_DAILY_QUOTA` and `API_SPORTS_PER_MINUTE`, keeps a 5% reserve, and uses the provider's `x-ratelimit-requests-remaining` header when it reports less than the local count.
- **Backoff.** Errors and rate limits trigger exponential backoff with jitter, honouring `Retry-After`. During backoff, readers get the last good data marked `stale` with its timestamp.

Rough sizing: polling every 15 s across a 2-hour window of live football uses about 480 requests. The free tier is fine for development, but a match day needs a paid tier.

## Webhooks

`POST /v1/webhooks/{provider}` checks an HMAC-SHA256 signature (`X-SMF-Signature: sha256=<hex>`, secret `WEBHOOK_SECRET`). It then passes the body to the provider's `parse_webhook`, and ingests the resulting snapshots through the same deduplicating pipeline as polling. API-Sports has no webhooks, so its adapter raises `NotSupported` and the endpoint returns 501. The demo provider accepts `{"match_ids": [...]}` pings, which exercise the path end to end. A future push-capable provider, or a relay in front of Sportradar push feeds, only needs to implement `parse_webhook`.

## Adding a provider

1. Implement `SportsDataProvider` and map its statuses onto `MatchStatus`. Make every time UTC; naive datetimes are rejected.
2. Give events stable IDs if the feed has them. Otherwise use `match_state.fingerprint`, which tolerates clock corrections.
3. Return `None` (not 0) for missing numbers, and report honest `capabilities()`.
4. Add sample-payload tests like `tests/test_api_sports.py`.

## Rights and attribution

- The app never ships provider logos, crests, photos or video. Team badges are generated initials.
- Show the provider's attribution where its terms require it. The Settings → About the data line names the provider in production.
- News: only feeds listed in `NEWS_FEEDS` with a `permission` field are read. Record your licence or agreement there.
- Highlights and audio: only links that the provider or rights holder supplies are shown, with the rights holder's name.
