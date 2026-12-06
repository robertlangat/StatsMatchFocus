# Push notifications with Firebase Cloud Messaging

Push credentials stay on the server. The app holds only the public `google-services.json` config and its own FCM registration token.

## 1. Create the Firebase project

1. Go to https://console.firebase.google.com and create a project (Analytics is not needed).
2. **Add app → Android**, with package name `com.statsmatchfocus`.
3. Download `google-services.json` and put it at `android/app/google-services.json`. It is git-ignored. The Gradle build applies the Google Services plugin only when this file exists, so a fresh clone still builds without it.
4. Rebuild: `./gradlew :app:installDebug`. **Settings → Notifications** no longer shows "Push delivery is not configured".

## 2. Give the backend a service account

1. In Firebase: **Project settings → Service accounts → Generate new private key**.
2. Store the JSON file outside the repository (for example `/etc/statsmatchfocus/fcm.json`).
3. In `backend/.env`:

   ```
   FCM_ENABLED=true
   FCM_PROJECT_ID=<project id>
   FCM_SERVICE_ACCOUNT_FILE=/etc/statsmatchfocus/fcm.json
   ```

The backend signs a JWT with the service-account key (RS256), exchanges it for an OAuth token, and calls the FCM HTTP v1 API (`projects/<id>/messages:send`). Transient errors (429/5xx) are retried with backoff. A token that FCM reports as unregistered is cleared from the device record.

## 3. How alerts flow

1. The app creates an anonymous install ID and uploads `PUT /v1/devices/{install_id}` with its FCM token, follows, per-follow alert kinds, muted matches and the global on/off switch. It does this again whenever any of these change.
2. The poller or a webhook ingests a provider snapshot. `reconcile` computes what changed, and `plan_alerts` turns those changes into alerts with deterministic dedup keys.
3. `NotificationDispatcher` sends each alert once per device. It records the (key, device) pair in `notification_log` before sending, so retries and parallel workers cannot send it twice.
4. Messages are **data-only**, sent with high Android priority. `SmfMessagingService` builds the notification itself. This lets the app:
   - drop repeats it has already shown (FCM can deliver twice),
   - replace a goal notification with "Goal ruled out" (same tag and ID), and
   - open `statsmatchfocus://match/{id}` when tapped.
5. Android 13+ asks for `POST_NOTIFICATIONS` the first time the user turns alerts on, not at launch.

Alert kinds: match start, goals, touchdowns, other scores (off by default), red cards, final score, and postponed/cancelled/rescheduled. Corrections always reach devices that received the original alert.

## 4. Test on a phone

1. Run the backend in demo mode with FCM enabled. Install the app built with your `google-services.json`, pointing at your computer's LAN IP.
2. In the app, follow **Northbridge Rovers** and turn on **Match alerts**.
3. Send a test alert: `curl -X POST <backend>/v1/demo/push-test/<install-id>`.
4. Put the app in the background, then run `curl -X POST <backend>/v1/demo/matches/demo-fb-live-1/advance` repeatedly. You should get one goal alert per goal and no alert for the duplicate retry. When VAR rules out the 58' goal, its notification is replaced. Tapping a notification opens the match.

This end-to-end check on a physical device is still **pending** (see VERIFICATION.md).
