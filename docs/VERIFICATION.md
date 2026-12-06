# Verification record

Initial build, 6 December 2026. The build environment had Python 3.13, PostgreSQL 16, JDK 21 and Gradle 8.14 with its bundled Kotlin 2.0.21 compiler and JUnit 4.13.2. It had **no Android SDK and no package downloads** (no pip, Maven or Google repositories). That limit decided what could be run here.

## Verified here

| Check | Command | Result |
|---|---|---|
| Backend unit and integration tests | `cd backend && pytest -rs` | **63 passed**, 1 skipped (`tests/test_api.py`, because FastAPI was not installed) |
| Backend static types | `mypy app --ignore-missing-imports` | No issues in 28 files |
| PostgreSQL schema and every store statement | `python scripts/verify_postgres_sql.py \| psql -v ON_ERROR_STOP=1 …` against PostgreSQL 16.15 | Schema applies twice (idempotent). Upserts, duplicate-claim guard, cascade deletes and demo reset all pass |
| Demo event sequences through the real pipeline | `python -m app.simulate` and `--gridiron` | Football: 6 pushes (goal, goal, "Goal ruled out", red card, goal, full time); the duplicate retry sent nothing. American football: 5 pushes, including "Touchdown overturned" |
| Android `:core` module (models, parser, display rules) | Compiled with Gradle's bundled `kotlin-compiler-embeddable` 2.0.21; run with JUnit 4.13.2 | **26 tests OK** |
| Backend ↔ app contract | `scripts/export_contract_fixtures.py` writes real API responses; `ApiParserTest` parses them | Every endpoint the app uses parses, including the VAR-retracted goal and null statistics |
| Android `:app` sources | Kotlin parser over all app sources | No syntax errors. Type checking needs the Android SDK and libraries (not available here) |

### What the tests cover (Definition of Done)

- **Duplicate events:** identical resends, duplicates inside one payload, retried webhooks, a second worker sharing the store, and FCM double delivery on the device (`test_match_state`, `test_notifications`, `RulesTest`).
- **Score corrections:** a goal dropped by the feed after VAR, explicit retraction and reinstatement, a touchdown overturned on review, and corrections that replace the original notification and reach only devices that saw it.
- **Postponed matches:** postponed with a reason, cancelled, rescheduled with the original kick-off kept, and status-change alerts.
- **Local time conversion:** Nairobi (UTC+3) day windows, a 23-hour DST day in New York, a late kick-off moving to the next local day, chips in three zones, a London DST boundary, and rejection of naive datetimes.
- **Stale or missing data:** provider failure serves cached data marked stale with its timestamp; backoff and quota exhaustion serve stale data instead of calling; no cache gives "Unavailable" rather than an empty page; old live data is flagged; `null` statistics stay `null` end to end and render as "Unavailable"; device-side offline fallback.
- **Demo coverage:** fixtures for all six sports, every status, and a scripted score update plus correction.

## Not verified here (needs a normal developer machine or CI)

| Item | Why | How to verify |
|---|---|---|
| `./gradlew :app:assembleDebug` (APK build) | No Android SDK or Google Maven access | Run locally or let `.github/workflows/ci.yml` run on push; it uploads the APK |
| `:app` unit tests (`SportsRepositoryTest`: offline cache fallback) | Needs OkHttp/MockWebServer from Maven | `./gradlew :app:testDebugUnitTest` (also in CI) |
| Instrumented `FollowPersistenceTest` (follows survive restart) | Needs an emulator or device | `./gradlew :app:connectedDebugAndroidTest` |
| FastAPI HTTP tests (`tests/test_api.py`) | FastAPI not installable here | `pip install -r requirements-dev.txt && pytest` (also in CI) |
| `PostgresStore` through psycopg | Driver not installable here (the SQL itself was verified with psql) | Run the backend with `DATABASE_URL` set |
| UI flows: pick a date, Live now, open match, follow a team, restart and see it | Needs a device | Manual pass on an emulator (checklist below) |

## Real-world checks still pending

1. **Live provider coverage.** Confirm each `coverage.json` league ID with `GET /leagues` on a real API-Sports key. Check that events, lineups and statistics arrive for each competition on your plan, and whether CFL is offered at all.
2. **Payload fidelity.** The API-Sports adapter was tested against sample payloads built from the documented shapes, not against live responses. Specifically confirm: substitution `player`/`assist` order, VAR "Goal cancelled" handling, `null` vs 0 in statistics, and the NFL/NHL event formats.
3. **Data latency.** Measure the time from a real goal to the app's score (provider delay + 15 s poll + client refresh) and to the push alert.
4. **Quota under load.** Watch `x-ratelimit-requests-remaining` across a full match day and tune `POLL_INTERVAL_SECONDS` and the TTLs.
5. **Push delivery on a physical Android device.** Test background and killed-app delivery, Android 13+ permission prompt, Doze/battery saver, a correction replacing the original notification, and the deep link opening the match (see FIREBASE.md §4).
6. **Text-to-speech.** Check read-aloud with the device's installed engine and language.
7. **Accessibility pass.** TalkBack walk-through of Scores and Match, plus a check at 200% font size.
8. **Licensing.** Confirm API-Sports display and attribution terms for your use, and record a permission for each news feed before enabling it.

## Manual checklist (emulator, demo mode)

- [ ] Scores opens on Today with the DEMO banner. Yesterday shows only finished matches; tomorrow includes a cancelled cup tie.
- [ ] The calendar icon picks any date; the date rail updates.
- [ ] **Live now** shows 7 live or break matches across all six sports.
- [ ] Open Portwell v Northbridge: timeline, Stats (xG shows "Unavailable"), Lineups 4-2-3-1 v 4-3-3, live Table.
- [ ] Advance the demo script: the score updates within 15 s, and the ruled-out goal is struck through with its VAR reason.
- [ ] Follow Northbridge Rovers. Force-stop the app and reopen: the follow is still there, and its match is under "Your teams and matches".
- [ ] Turn on airplane mode and reopen Scores: cached scores show with "Can't refresh. Showing scores saved at HH:MM".
- [ ] Settings → Dark theme applies at once; preferred sports filter Scores.
