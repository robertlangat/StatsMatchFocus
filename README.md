# StatsMatchFocus

Live scores and statistics for football, American football, basketball, ice hockey, tennis and cricket. The app is built to answer three questions quickly:

1. **What's live right now?** Open Scores and tap **Live now**.
2. **What happened in my match?** Tap any match to see its timeline, stats, lineups, table and commentary.
3. **When does my team play next?** Follow the team. Its matches move to the top of Scores, and its page shows the next fixtures.

```
android/   Kotlin + Jetpack Compose + Material 3 app (Room, DataStore, FCM)
  core/    Pure-Kotlin models, API parser and display rules (unit-tested on the JVM)
  app/     Android UI, storage, push handling
backend/   Python FastAPI service + PostgreSQL schema
  app/providers/   Provider interface, deterministic demo provider, API-Sports adapter
  app/services/    Shared cache, quota/backoff, ingest pipeline, alerts, FCM sender
docs/      Architecture, provider coverage, Firebase setup, verification record
```

## Quick start (demo mode, no paid credentials)

### 1. Backend

Requires Python 3.11+.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # demo defaults; no keys needed
uvicorn app.api:app --reload --host 0.0.0.0 --port 8000
```

Open http://localhost:8000/docs for the interactive API. Without `DATABASE_URL`, demo mode keeps its data in memory. To use PostgreSQL instead:

```bash
docker compose up -d db
echo "DATABASE_URL=postgresql://smf:smf@localhost:5432/statsmatchfocus" >> .env
```

Or run the whole stack in Docker: `docker compose up --build`.

### 2. Android app

Requires Android Studio (Ladybug or newer) or JDK 17 with the Android SDK (API 35).

```bash
cd android
./gradlew :app:assembleDebug           # APK: app/build/outputs/apk/debug/app-debug.apk
./gradlew :app:installDebug            # install on a running emulator or connected phone
```

The debug build talks to `http://10.0.2.2:8000/`, which is your computer as seen from the Android emulator. For a physical phone on the same Wi-Fi, use your computer's LAN address:

```bash
./gradlew :app:installDebug -Psmf.apiBaseUrl=http://192.168.1.20:8000/
```

Release builds only allow HTTPS.

### 3. Try the demo

Demo data is fictional and labelled **DEMO** throughout the app. It includes results, live games, fixtures, a postponed match, a cancelled match and a rescheduled match for all six sports.

To play a scripted event sequence: open **Portwell City v Northbridge Rovers** (football) or **Timber Bay v Granite Falls** (American football), then advance the script:

```bash
curl -X POST localhost:8000/v1/demo/matches/demo-fb-live-1/advance   # repeat 8 times
curl -X POST localhost:8000/v1/demo/matches/demo-af-live-1/advance   # repeat 5 times
curl -X POST localhost:8000/v1/demo/reset                            # start again
```

The football script covers a goal, a duplicated provider retry, half-time, a goal that VAR rules out (the score is corrected and the alert is replaced), a red card, a winner and full time. The American football script includes a touchdown overturned on review.

To see the same sequence with the alerts it would send, without running a server:

```bash
cd backend && python -m app.simulate            # football
python -m app.simulate --gridiron               # American football
```

## Tests

```bash
cd backend && pytest -rs                       # domain, pipeline, cache, adapter, push, API
cd backend && python scripts/verify_postgres_sql.py | psql -v ON_ERROR_STOP=1 "$DATABASE_URL"
cd android && ./gradlew :core:test :app:testDebugUnitTest
cd android && ./gradlew :app:connectedDebugAndroidTest   # needs an emulator or phone
```

The tests cover duplicate events, score corrections and VAR retractions, postponed and rescheduled matches, local-time conversion (including DST and late kick-offs), and stale or missing data. `.github/workflows/ci.yml` runs the backend tests against PostgreSQL 16 and builds the debug APK on every push.

## Push notifications (Firebase)

Push is optional in demo mode. To set it up, follow [docs/FIREBASE.md](docs/FIREBASE.md). In short:

1. Create a Firebase project, add the Android app `com.statsmatchfocus`, and save `google-services.json` to `android/app/`. The build applies the Google Services plugin only when this file exists.
2. Download a service-account key and set `FCM_ENABLED=true`, `FCM_PROJECT_ID`, and `FCM_SERVICE_ACCOUNT_FILE` in `backend/.env`. Keep the key outside the repo.
3. Turn on **Settings → Match alerts** in the app. Android 13+ asks for notification permission at this point.
4. `curl -X POST localhost:8000/v1/demo/push-test/<install-id>` sends a test alert. The install ID is in the backend log line for `PUT /v1/devices/...`.

## Switching from demo to production

```bash
# backend/.env
APP_MODE=production
PROVIDER=api_sports
API_SPORTS_KEY=<your key from dashboard.api-sports.io>
API_SPORTS_DAILY_QUOTA=7500        # match your plan
API_SPORTS_PER_MINUTE=300
DATABASE_URL=postgresql://...      # required in production
DEMO_CONTROLS_ENABLED=false        # required in production
WEBHOOK_SECRET=<random>
FCM_ENABLED=true ...
```

Production refuses to start if it would use the demo provider, has no PostgreSQL, or has demo controls enabled. Demo records are rejected by a production store. Choose your competitions in `backend/config/coverage.json`, and confirm each league ID on your own key first. See [docs/PROVIDERS.md](docs/PROVIDERS.md) for coverage, pricing and limits.

Build the app against your HTTPS backend with `./gradlew :app:assembleRelease -Psmf.apiBaseUrl=https://api.example.com/` (configure signing first).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): data flow, deduplication, corrections, freshness and time handling
- [docs/PROVIDERS.md](docs/PROVIDERS.md): provider choice, per-sport feature coverage, credentials and quotas
- [docs/FIREBASE.md](docs/FIREBASE.md): push setup, end to end
- [docs/VERIFICATION.md](docs/VERIFICATION.md): what was verified, how, and what still needs real-world checks

## Content and licensing rules built in

- Demo teams, players, venues, headlines and the app icon are original. The app draws initials badges, not club crests.
- The For You feed only reads news feeds that the operator lists with a recorded `permission`. It shows the headline, source, time and a link to the original article, never the full text.
- Highlights and audio appear only when the provider or rights holder supplies a URL, and they show who supplied them.
- Read-aloud uses the phone's own text-to-speech engine. The app labels it **"Read aloud (device text-to-speech)"**, not "AI-free", because common TTS engines use machine-learned voices.
