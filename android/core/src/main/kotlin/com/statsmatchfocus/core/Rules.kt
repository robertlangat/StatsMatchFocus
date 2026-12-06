package com.statsmatchfocus.core

import java.time.Duration
import java.time.Instant
import java.time.ZoneId

// ---------------------------------------------------------------- freshness

data class FreshnessUi(
    /** Always-visible caption such as "Updated 14:32". Null before the first load. */
    val caption: String?,
    /** Warning banner text, or null when data is current. */
    val warning: String?,
) {
    val isStale: Boolean get() = warning != null
}

object FreshnessRules {
    /**
     * @param server freshness reported by the backend for the data on screen
     * @param savedAt when this device last stored a successful response
     * @param refreshError non-null when the latest refresh failed and cached data is shown
     */
    fun describe(
        server: Freshness,
        savedAt: Instant?,
        refreshError: String?,
        hasLiveMatches: Boolean,
        now: Instant,
        zone: ZoneId,
        liveMaxAgeSeconds: Long = 90,
    ): FreshnessUi {
        val updated = server.lastUpdated ?: savedAt
        val caption = updated?.let { "Updated ${TimeText.localTime(it, zone)}" }
        if (refreshError != null) {
            val at = savedAt ?: updated
            val text = if (at != null) "Can't refresh. Showing scores saved at ${TimeText.localTime(at, zone)} – they may be out of date."
            else "Can't refresh and nothing is saved yet."
            return FreshnessUi(caption, text)
        }
        if (server.stale) {
            val at = updated?.let { " Last update ${TimeText.localTime(it, zone)}." } ?: ""
            return FreshnessUi(caption, "Scores may be out of date.$at")
        }
        if (hasLiveMatches && updated != null && Duration.between(updated, now).seconds > liveMaxAgeSeconds) {
            return FreshnessUi(caption, "Live scores may be out of date. Last update ${TimeText.localTime(updated, zone)}.")
        }
        return FreshnessUi(caption, null)
    }
}

// ---------------------------------------------------------------- follows

enum class FollowKind(val key: String) {
    TEAM("team"), MATCH("match"), COMPETITION("competition"), PLAYER("player");

    companion object {
        fun fromKey(key: String): FollowKind? = entries.firstOrNull { it.key == key }
    }
}

object AlertKinds {
    const val MATCH_START = "match_start"
    const val GOAL = "goal"
    const val TOUCHDOWN = "touchdown"
    const val OTHER_SCORE = "other_score"
    const val RED_CARD = "red_card"
    const val FINAL_SCORE = "final_score"
    const val STATUS_CHANGE = "status_change"

    val ALL = listOf(MATCH_START, GOAL, TOUCHDOWN, OTHER_SCORE, RED_CARD, FINAL_SCORE, STATUS_CHANGE)
    val DEFAULT = setOf(MATCH_START, GOAL, TOUCHDOWN, RED_CARD, FINAL_SCORE, STATUS_CHANGE)

    fun label(kind: String): String = when (kind) {
        MATCH_START -> "Match start"
        GOAL -> "Goals"
        TOUCHDOWN -> "Touchdowns"
        OTHER_SCORE -> "Other scores (field goals, safeties)"
        RED_CARD -> "Red cards"
        FINAL_SCORE -> "Final score"
        STATUS_CHANGE -> "Postponed, cancelled or rescheduled"
        else -> kind
    }

    /** Alert kinds that make sense for a sport; others are hidden in settings. */
    fun forSport(sport: Sport?): List<String> = when (sport) {
        Sport.FOOTBALL -> listOf(MATCH_START, GOAL, RED_CARD, FINAL_SCORE, STATUS_CHANGE)
        Sport.AMERICAN_FOOTBALL -> listOf(MATCH_START, TOUCHDOWN, OTHER_SCORE, FINAL_SCORE, STATUS_CHANGE)
        Sport.ICE_HOCKEY -> listOf(MATCH_START, GOAL, FINAL_SCORE, STATUS_CHANGE)
        null -> ALL
        else -> listOf(MATCH_START, FINAL_SCORE, STATUS_CHANGE)
    }
}

data class Follow(
    val kind: FollowKind,
    val id: String,
    val name: String,
    val sport: Sport?,
    val alerts: Set<String> = AlertKinds.DEFAULT,
    val muted: Boolean = false,
)

object FollowRules {
    fun teamIds(follows: List<Follow>) = follows.filter { it.kind == FollowKind.TEAM }.map { it.id }.toSet()
    fun competitionIds(follows: List<Follow>) = follows.filter { it.kind == FollowKind.COMPETITION }.map { it.id }.toSet()
    fun matchIds(follows: List<Follow>) = follows.filter { it.kind == FollowKind.MATCH }.map { it.id }.toSet()

    /** Matches the fan cares about most, shown above the competition groups. */
    fun yourMatches(groups: List<CompetitionGroup>, follows: List<Follow>): List<MatchSummary> {
        val teams = teamIds(follows)
        val matches = matchIds(follows)
        return groups.flatMap { it.matches }
            .filter { it.id in matches || it.home.id in teams || it.away.id in teams }
            .sortedWith(compareBy<MatchSummary>({ !it.status.isActive }, { it.startTime }))
    }

    /** Followed competitions first, then groups featuring followed teams, then the server's order. */
    fun order(groups: List<CompetitionGroup>, follows: List<Follow>): List<CompetitionGroup> {
        val comps = competitionIds(follows)
        val teams = teamIds(follows)
        return groups.withIndex().sortedWith(compareBy(
            { it.value.competitionId !in comps },
            { g -> g.value.matches.none { it.home.id in teams || it.away.id in teams } },
            { it.index },
        )).map { it.value.copy(followed = it.value.followed || it.value.competitionId in comps) }
    }

    fun liveOnly(groups: List<CompetitionGroup>): List<CompetitionGroup> =
        groups.mapNotNull { g -> g.matches.filter { it.status.isActive }.takeIf { it.isNotEmpty() }?.let { g.copy(matches = it) } }

    fun filterSports(groups: List<CompetitionGroup>, sports: Set<Sport>): List<CompetitionGroup> =
        if (sports.isEmpty()) groups else groups.filter { it.sport in sports }
}

// ---------------------------------------------------------------- push alerts

data class IncomingAlert(
    val kind: String,
    val matchId: String,
    val title: String,
    val body: String,
    val dedupKey: String,
    val tag: String,
    val correctsKey: String?,
    val deepLink: String?,
    val isDemo: Boolean,
) {
    companion object {
        fun fromData(data: Map<String, String>): IncomingAlert? {
            if (data["type"] != "match_alert") return null
            val matchId = data["match_id"] ?: return null
            val key = data["dedup_key"] ?: return null
            return IncomingAlert(
                kind = data["kind"] ?: "unknown", matchId = matchId, title = data["title"] ?: "Match update",
                body = data["body"] ?: "", dedupKey = key, tag = data["tag"] ?: "$matchId:$key",
                correctsKey = data["corrects_key"], deepLink = data["deep_link"], isDemo = data["demo"] == "true",
            )
        }
    }
}

sealed interface AlertDecision {
    /** Post (or replace, when [replaces] is true) the notification identified by [tag]. */
    data class Show(val tag: String, val replaces: Boolean) : AlertDecision
    data class Drop(val reason: String) : AlertDecision
}

/**
 * Last line of deduplication on the device: FCM can deliver the same message
 * twice, and the server's guarantees end once a message is handed to FCM.
 */
class AlertDeduplicator(private val capacity: Int = 300) {
    private val seen = object : LinkedHashMap<String, Unit>(capacity, 0.75f, false) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Unit>?) = size > capacity
    }

    @Synchronized
    fun decide(alert: IncomingAlert, alertsEnabled: Boolean, mutedMatchIds: Set<String>): AlertDecision {
        if (!alertsEnabled) return AlertDecision.Drop("alerts disabled")
        if (alert.matchId in mutedMatchIds) return AlertDecision.Drop("match muted")
        if (seen.containsKey(alert.dedupKey)) return AlertDecision.Drop("duplicate")
        seen[alert.dedupKey] = Unit
        return AlertDecision.Show(alert.tag, replaces = alert.correctsKey != null)
    }

    @Synchronized
    fun keys(): List<String> = seen.keys.toList()

    @Synchronized
    fun restore(keys: List<String>) {
        keys.takeLast(capacity).forEach { seen[it] = Unit }
    }

    companion object {
        /** Stable notification id for a tag so a correction replaces the original. */
        fun notificationId(tag: String): Int = tag.hashCode() and 0x7fffffff
    }
}
