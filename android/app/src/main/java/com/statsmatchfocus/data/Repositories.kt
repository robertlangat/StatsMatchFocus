package com.statsmatchfocus.data

import com.statsmatchfocus.core.ApiParser
import com.statsmatchfocus.core.CommentaryPage
import com.statsmatchfocus.core.Competition
import com.statsmatchfocus.core.CompetitionPage
import com.statsmatchfocus.core.FeedPage
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.MatchDetail
import com.statsmatchfocus.core.Meta
import com.statsmatchfocus.core.PlayerPage
import com.statsmatchfocus.core.ScoresPage
import com.statsmatchfocus.core.SearchResults
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.core.TeamPage
import com.statsmatchfocus.data.local.CacheDao
import com.statsmatchfocus.data.local.CachedResponse
import com.statsmatchfocus.data.local.FollowDao
import com.statsmatchfocus.data.local.FollowEntity
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** A screen's data plus where it came from. */
data class Loaded<T>(
    val data: T?,
    /** When this device stored the response being shown. */
    val savedAt: Instant?,
    /** Non-null when the latest refresh failed (data, if any, is from the cache). */
    val error: String?,
)

class SportsRepository(
    private val api: ApiClient,
    private val cache: CacheDao,
    private val clock: () -> Instant = Instant::now,
) {
    /**
     * Network first, falling back to the last saved copy. Cached copies are
     * returned with their save time and the failure reason so the UI can mark
     * them as possibly out of date instead of pretending they are live.
     */
    suspend fun <T> load(key: String, path: String, query: Map<String, String?>, parse: (String) -> T): Loaded<T> {
        return try {
            val body = api.get(path, query)
            val parsed = parse(body)
            val now = clock()
            cache.put(CachedResponse(key, body, now.toEpochMilli()))
            Loaded(parsed, now, null)
        } catch (e: Exception) {
            val cached = cache.get(key)
            val data = cached?.let { runCatching { parse(it.json) }.getOrNull() }
            Loaded(data, cached?.let { Instant.ofEpochMilli(it.savedAtMillis) }, ApiClient.friendlyError(e))
        }
    }

    /** Cached copy only, for an instant first paint before the network answers. */
    suspend fun <T> cached(key: String, parse: (String) -> T): Loaded<T>? {
        val cached = cache.get(key) ?: return null
        val data = runCatching { parse(cached.json) }.getOrNull() ?: return null
        return Loaded(data, Instant.ofEpochMilli(cached.savedAtMillis), null)
    }

    fun scoresKey(day: LocalDate, zone: ZoneId) = "scores:$day:${zone.id}"

    suspend fun scores(day: LocalDate, zone: ZoneId, teams: Set<String>, competitions: Set<String>): Loaded<ScoresPage> =
        load(scoresKey(day, zone), "v1/scores", mapOf(
            "date" to day.toString(), "tz" to zone.id,
            "teams" to teams.joinToString(","), "competitions" to competitions.joinToString(","),
        ), ApiParser::scores)

    suspend fun match(id: String): Loaded<MatchDetail> = load("match:$id", "v1/matches/$id", emptyMap(), ApiParser::matchDetail)

    suspend fun commentary(id: String): Loaded<CommentaryPage> =
        load("commentary:$id", "v1/matches/$id/commentary", emptyMap(), ApiParser::commentary)

    suspend fun competition(id: String): Loaded<CompetitionPage> =
        load("competition:$id", "v1/competitions/$id", emptyMap(), ApiParser::competitionPage)

    suspend fun competitions(): Loaded<List<Competition>> =
        load("competitions", "v1/competitions", emptyMap(), ApiParser::competitions)

    suspend fun team(id: String): Loaded<TeamPage> = load("team:$id", "v1/teams/$id", emptyMap(), ApiParser::teamPage)

    suspend fun player(id: String): Loaded<PlayerPage> = load("player:$id", "v1/players/$id", emptyMap(), ApiParser::playerPage)

    suspend fun search(q: String): Loaded<SearchResults> =
        load("search:${q.lowercase()}", "v1/search", mapOf("q" to q), ApiParser::search)

    suspend fun feed(teams: Set<String>, competitions: Set<String>, sports: Set<Sport>): Loaded<FeedPage> =
        load("feed:${teams.sorted()}:${competitions.sorted()}", "v1/feed", mapOf(
            "teams" to teams.joinToString(","), "competitions" to competitions.joinToString(","),
            "sports" to sports.joinToString(",") { it.key },
        ), ApiParser::feed)

    suspend fun meta(): Loaded<Meta> = load("meta", "v1/meta", emptyMap(), ApiParser::meta)

    suspend fun pruneOldCache(maxAgeDays: Long = 14) {
        cache.prune(clock().minusSeconds(maxAgeDays * 86_400).toEpochMilli())
    }
}

class FollowRepository(private val dao: FollowDao, private val clock: () -> Instant = Instant::now) {
    val follows: Flow<List<Follow>> = dao.observeAll().map { rows -> rows.mapNotNull(::toFollow) }

    suspend fun all(): List<Follow> = dao.all().mapNotNull(::toFollow)

    suspend fun isFollowing(kind: FollowKind, id: String) = dao.find(kind.key, id) != null

    suspend fun follow(follow: Follow) {
        val existing = dao.find(follow.kind.key, follow.id)
        dao.upsert(FollowEntity(follow.kind.key, follow.id, follow.name, follow.sport?.key,
            follow.alerts.joinToString(","), follow.muted, existing?.createdAtMillis ?: clock().toEpochMilli()))
    }

    suspend fun unfollow(kind: FollowKind, id: String) = dao.delete(kind.key, id)

    suspend fun toggle(follow: Follow): Boolean {
        return if (isFollowing(follow.kind, follow.id)) {
            unfollow(follow.kind, follow.id); false
        } else {
            follow(follow); true
        }
    }

    suspend fun setMuted(kind: FollowKind, id: String, muted: Boolean) {
        dao.find(kind.key, id)?.let { dao.upsert(it.copy(muted = muted)) }
    }

    suspend fun setAlerts(kind: FollowKind, id: String, alerts: Set<String>) {
        dao.find(kind.key, id)?.let { dao.upsert(it.copy(alerts = alerts.joinToString(","))) }
    }

    private fun toFollow(e: FollowEntity): Follow? {
        val kind = FollowKind.fromKey(e.kind) ?: return null
        return Follow(kind, e.targetId, e.name, Sport.fromKey(e.sport),
            e.alerts.split(',').filter { it.isNotBlank() }.toSet(), e.muted)
    }
}

/**
 * Keeps the backend's copy of this install's follows and alert choices in
 * step with the device, so the server knows where to send pushes.
 */
class DeviceSync(private val api: ApiClient, private val settings: SettingsStore) {
    suspend fun sync(follows: List<Follow>, userSettings: UserSettings): Result<Unit> = runCatching {
        val installId = settings.ensureInstallId()
        val body = JSONObject()
            .put("platform", "android")
            .put("fcm_token", userSettings.fcmToken ?: JSONObject.NULL)
            .put("alerts_enabled", userSettings.alertsEnabled)
            .put("preferred_sports", JSONArray(userSettings.preferredSports.map { it.key }))
            .put("muted_match_ids", JSONArray(follows.filter { it.kind == FollowKind.MATCH && it.muted }.map { it.id }))
            .put("follows", JSONArray(follows.filter { !(it.kind == FollowKind.MATCH && it.muted) }.map {
                JSONObject().put("kind", it.kind.key).put("id", it.id).put("alerts", JSONArray(it.alerts.toList()))
            }))
        api.put("v1/devices/$installId", body.toString())
        Unit
    }
}
