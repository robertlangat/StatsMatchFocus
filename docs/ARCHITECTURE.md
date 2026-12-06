# Architecture

```
 Android app ──HTTPS──▶ FastAPI (backend/app/api.py)
   Room cache              │
   DataStore prefs         ├── Queries (read models) ──▶ ProviderGateway ──▶ SportsDataProvider
   FCM service             │                              (shared cache,       ├─ DemoProvider
                           │                               single-flight,      └─ ApiSportsProvider
                           │                               quota, backoff)
                           ├── LiveRefresher (poll) ─┐
                           ├── Webhooks ─────────────┼─▶ MatchPipeline: reconcile → save → plan alerts → dispatch
                           └── Demo controls ────────┘                         │                     │
                                                                          PostgreSQL           FCM HTTP v1
```

## Backend

| Module | Role |
|---|---|
| `domain/models.py` | Provider-neutral dataclasses. All times are aware UTC. Missing numbers are `None`. |
| `domain/match_state.py` | `reconcile()` diffs an incoming snapshot against the stored state. |
| `domain/commentary.py` | Factual text updates derived from events; merges with licensed commentary. |
| `services/gateway.py` | Cache with TTLs, single-flight, quota reservation, backoff, stale fallback. |
| `services/pipeline.py` | `MatchPipeline.ingest()` (shared by poller, webhook and reads) and `LiveRefresher`. |
| `services/notifications.py` | `plan_alerts()` and `NotificationDispatcher`. |
| `services/queries.py` | JSON read models for each endpoint, without FastAPI so they can be tested directly. |
| `store/` | `MemoryStore` (demo and tests) and `PostgresStore` (psycopg 3). The schema is in `store/schema.sql`. |

### Deduplication and corrections

1. **Within the feed.** `reconcile` collapses repeated events in a payload and ignores identical resends. It also ignores snapshots older than the stored one (`provider_updated_at`), so a late retry can't roll a score back. Events without provider IDs are fingerprinted. If a fingerprint changes only because the clock was corrected (45' → 45+1'), the event is paired with its earlier version within 180 s of play, so it stays one event.
2. **Retractions.** If a complete snapshot no longer contains an event, that event is kept and marked `retracted`. An explicit `retracted` flag from the provider is honoured, and a VAR entry in the same update becomes the reason. A scoring retraction, or any drop in score, sets `score_corrected`. An event that comes back is `reinstated`.
3. **Alerts.** Each alert has a deterministic key: `match:event:kind`, `match:final:2-1`, `match:status:postponed`, and so on. `claim_notification` inserts (key, device) atomically into `notification_log` before sending. Corrections go only to devices whose log holds the original key, and they reuse its Android tag so the phone replaces the wrong notification. The first time a match is seen, the pipeline only stores it, so a restart never replays old goals as new alerts.
4. **On the device.** `AlertDeduplicator` remembers the last 300 keys across restarts and drops repeat FCM deliveries.

### Freshness

Every response carries `freshness: {last_updated, stale, reason}`. Data is stale when the provider call failed and cached data was served, when the quota or backoff blocked a refresh, or when live data is older than `STALE_AFTER_SECONDS`. The app adds its own layer: if the device can't reach the backend, it shows the last saved response with its save time and a warning banner. Cached fixtures, results and follows stay available offline.

### Time

The provider sends times in UTC, and the backend stores them as `TIMESTAMPTZ`. The client sends its IANA zone when it asks for a day. The backend turns that local day into a half-open UTC window, using the zone's own midnights so DST days are 23 or 25 hours long. It fetches the UTC dates that overlap the window from a per-UTC-date cache shared by everyone. The app formats every instant with `ZoneId.systemDefault()`.

### Demo isolation

Demo records carry `is_demo`. A store created for production (`allow_demo=False`) raises `DemoDataRejected` on demo writes. Settings validation forbids the demo provider and demo controls in production. Demo matches are labelled in API responses, in every match row ("DEMO"), on a banner, and in notification titles.

## Android

| Layer | Contents |
|---|---|
| `:core` (pure Kotlin) | Models; `ApiParser` (tolerant JSON → models); `StatusLabels` (chip text + spoken text for every status); `TimeText`; `StatText` ("Unavailable" for null); `ScoreBreakdown` (sets, innings, quarters, periods); `StandingsColumns` per sport; `FreshnessRules`; `FollowRules`; `AlertDeduplicator`. |
| `data/` | `ApiClient` (OkHttp); Room `cached_response` (raw JSON per request) and `follow` tables; DataStore `UserSettings`; `SportsRepository` (network first, cache fallback with save time); `FollowRepository`; `DeviceSync`. |
| `notifications/` | `SmfMessagingService` and `AlertNotifier` (channels, replace-by-tag, deep link). |
| `ui/` | Scores (date rail, calendar, Live now, "Your teams", groups), Match (header, sport tables, timeline, stats, lineups, table, commentary with device read-aloud), Explore (search, competitions, coverage), Competition/Team/Player pages, For You (follows, alert choices, feed, onboarding empty state), Settings (theme, sports, alerts). |

### Accessibility

- Every status chip has text ("67'", "HT", "Postponed") and a spoken description ("Live, 67th minute"). Colour is never the only signal.
- Match rows merge into one spoken sentence: score, status, and demo label.
- Tap targets are at least 48 dp; match rows are at least 64 dp.
- Text uses `sp` sizes, so it follows the system font size. Headings are marked as headings for screen readers.

### Live refresh

The app polls only while the screen is resumed and something is live: Scores every 30 s, Match every 15 s. The backend serves these requests from its shared cache, so app polling never multiplies provider calls.
