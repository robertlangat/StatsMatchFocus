package com.statsmatchfocus.core

import java.time.Instant
import java.time.LocalDate

enum class Sport(val key: String, val label: String) {
    FOOTBALL("football", "Football"),
    AMERICAN_FOOTBALL("american_football", "American football"),
    BASKETBALL("basketball", "Basketball"),
    ICE_HOCKEY("ice_hockey", "Ice hockey"),
    TENNIS("tennis", "Tennis"),
    CRICKET("cricket", "Cricket");

    companion object {
        fun fromKey(key: String?): Sport? = entries.firstOrNull { it.key == key }
    }
}

enum class MatchStatus(val key: String) {
    SCHEDULED("scheduled"),
    LIVE("live"),
    BREAK("break"),
    FINISHED("finished"),
    POSTPONED("postponed"),
    CANCELLED("cancelled"),
    SUSPENDED("suspended"),
    UNKNOWN("unknown");

    val isActive: Boolean get() = this == LIVE || this == BREAK || this == SUSPENDED

    companion object {
        fun fromKey(key: String?): MatchStatus = entries.firstOrNull { it.key == key } ?: UNKNOWN
    }
}

enum class Side { HOME, AWAY }

data class TeamRef(val id: String, val name: String, val short: String?)

data class PeriodScore(
    val label: String,
    val home: Int?,
    val away: Int?,
    val homeDetail: String? = null,
    val awayDetail: String? = null,
)

data class Freshness(val lastUpdated: Instant?, val stale: Boolean, val reason: String?) {
    companion object {
        val UNKNOWN = Freshness(null, false, null)
    }
}

data class MatchSummary(
    val id: String,
    val sport: Sport,
    val competitionId: String,
    val competitionName: String,
    val status: MatchStatus,
    val statusDetail: String?,
    val startTime: Instant,
    val originalStartTime: Instant?,
    val clock: String?,
    val periodLabel: String?,
    val situation: String?,
    val home: TeamRef,
    val away: TeamRef,
    val homeScore: Int?,
    val awayScore: Int?,
    val periodScores: List<PeriodScore>,
    val venue: String?,
    val round: String?,
    val isDemo: Boolean,
)

data class CompetitionGroup(
    val competitionId: String,
    val name: String,
    val sport: Sport,
    val followed: Boolean,
    val matches: List<MatchSummary>,
)

data class ScoresPage(
    val date: LocalDate,
    val timeZone: String,
    val groups: List<CompetitionGroup>,
    val liveCount: Int,
    val freshness: Freshness,
    val demo: Boolean,
)

data class MatchEvent(
    val id: String,
    val type: String,
    val side: Side?,
    val clock: String?,
    val sortKey: Int,
    val playerName: String?,
    val assistName: String?,
    val detail: String?,
    val points: Int?,
    val retracted: Boolean,
    val retractionReason: String?,
)

data class StatLine(val key: String, val label: String, val home: Double?, val away: Double?, val unit: String?)

data class LineupPlayer(val id: String?, val name: String, val number: Int?, val position: String?, val captain: Boolean)

data class Lineup(
    val side: Side,
    val formation: String?,
    val starters: List<LineupPlayer>,
    val bench: List<LineupPlayer>,
    val coach: String?,
    val confirmed: Boolean,
)

data class StandingRow(
    val position: Int,
    val teamId: String,
    val teamName: String,
    val played: Int?,
    val won: Int?,
    val drawn: Int?,
    val lost: Int?,
    val scored: Int?,
    val conceded: Int?,
    val points: Int?,
    val form: String?,
    val group: String?,
)

data class Standings(
    val competitionId: String,
    val rows: List<StandingRow>,
    val live: Boolean,
    val highlightTeamIds: Set<String>,
)

data class Highlight(val id: String, val title: String, val url: String, val rightsHolder: String, val kind: String)

data class AudioSource(val url: String, val label: String, val rightsHolder: String)

data class MatchDetail(
    val summary: MatchSummary,
    val events: List<MatchEvent>,
    /** null = the provider has no statistics for this match ("Unavailable"). */
    val statistics: List<StatLine>?,
    val lineups: List<Lineup>?,
    val standings: Standings?,
    val highlights: List<Highlight>,
    val audio: AudioSource?,
    val commentaryAvailable: Boolean,
    val features: Map<String, String>,
    val freshness: Freshness,
)

data class CommentaryEntry(
    val id: String,
    val clock: String?,
    val sortKey: Int,
    val text: String,
    val source: String,
    val retracted: Boolean,
)

data class CommentaryPage(
    val matchId: String,
    /** "licensed" (provider commentary) or "derived" (built from official events). */
    val mode: String,
    val sourceLabel: String,
    val entries: List<CommentaryEntry>,
    val audio: AudioSource?,
    val freshness: Freshness,
)

data class Competition(
    val id: String,
    val sport: Sport,
    val name: String,
    val country: String?,
    val kind: String,
    val season: String?,
)

data class LeaderEntry(
    val rank: Int,
    val playerId: String?,
    val playerName: String,
    val teamName: String?,
    val value: Double?,
)

data class Leaders(val category: String, val label: String, val entries: List<LeaderEntry>)

data class CompetitionPage(
    val competition: Competition,
    val fixtures: List<MatchSummary>,
    val results: List<MatchSummary>,
    val standings: Standings?,
    val leaders: List<Leaders>,
    val features: Map<String, String>,
    val freshness: Freshness,
)

data class Team(
    val id: String,
    val sport: Sport,
    val name: String,
    val shortName: String,
    val country: String?,
    val competitionIds: List<String>,
)

data class Player(
    val id: String,
    val sport: Sport,
    val name: String,
    val teamId: String?,
    val position: String?,
    val nationality: String?,
    val shirtNumber: Int?,
    val birthYear: Int?,
    /** Missing values are null and shown as "Unavailable". */
    val seasonStats: Map<String, Double?>,
)

data class NewsItem(
    val id: String,
    val title: String,
    val summary: String?,
    val sourceName: String,
    val url: String,
    val publishedAt: Instant,
    val kind: String,
    val teamIds: List<String>,
    val competitionIds: List<String>,
    val sport: Sport?,
    val isDemo: Boolean,
    val relevant: Boolean,
)

data class TeamPage(
    val team: Team,
    val upcoming: List<MatchSummary>,
    val recent: List<MatchSummary>,
    val standings: Standings?,
    val squad: List<Player>?,
    val news: List<NewsItem>,
    val freshness: Freshness,
)

data class Performance(
    val matchId: String,
    val date: Instant,
    val opponent: String,
    val stats: Map<String, Double?>,
    val summary: String,
)

data class PlayerPage(val player: Player, val teamName: String?, val performances: List<Performance>)

data class SearchResults(
    val query: String,
    val competitions: List<Competition>,
    val teams: List<Team>,
    val players: List<Player>,
)

data class FeedPage(
    val personalized: Boolean,
    val items: List<NewsItem>,
    val suggestedCompetitions: List<Competition>,
    val demo: Boolean,
)

data class SportAvailability(
    val sport: Sport,
    val available: Boolean,
    val features: Map<String, String>,
    val notes: String?,
)

data class Meta(val mode: String, val provider: String, val demo: Boolean, val sports: List<SportAvailability>)
