package com.statsmatchfocus.core

import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToLong

/** The word shown for missing data, so it can never be read as zero. */
const val UNAVAILABLE = "Unavailable"

/** Visual tone for a status chip; the chip always carries text as well. */
enum class StatusTone { LIVE, BREAK, UPCOMING, FINISHED, PROBLEM }

data class StatusLabel(
    /** Short text on the chip, e.g. "67'", "HT", "FT", "19:45", "PPD". */
    val chip: String,
    /** Full sentence for screen readers, e.g. "Live, 67th minute". */
    val spoken: String,
    val tone: StatusTone,
)

object StatusLabels {
    private val timeFormat = DateTimeFormatter.ofPattern("HH:mm")

    fun breakWord(sport: Sport): String = when (sport) {
        Sport.FOOTBALL, Sport.BASKETBALL, Sport.AMERICAN_FOOTBALL -> "Half-time"
        Sport.ICE_HOCKEY -> "Intermission"
        Sport.CRICKET -> "Innings break"
        Sport.TENNIS -> "Break"
    }

    private fun finishedChip(sport: Sport) = if (sport == Sport.FOOTBALL) "FT" else "Final"

    fun of(match: MatchSummary, zone: ZoneId): StatusLabel = when (match.status) {
        MatchStatus.SCHEDULED -> {
            val local = match.startTime.atZone(zone)
            val time = timeFormat.format(local)
            val spoken = if (match.originalStartTime != null) "Rescheduled, starts at $time" else "Starts at $time"
            StatusLabel(time, spoken, StatusTone.UPCOMING)
        }
        MatchStatus.LIVE -> {
            val clock = match.clock?.takeIf { it.isNotBlank() }
            val period = match.periodLabel?.takeIf { it.isNotBlank() }
            val chip = when {
                match.sport == Sport.FOOTBALL && clock != null -> clock
                match.sport == Sport.TENNIS || match.sport == Sport.CRICKET -> period ?: "Live"
                clock != null && period != null -> "${shortPeriod(period)} $clock"
                else -> period ?: clock ?: "Live"
            }
            StatusLabel(chip, "Live, " + spokenProgress(match.sport, clock, period), StatusTone.LIVE)
        }
        MatchStatus.BREAK -> {
            val word = match.periodLabel?.takeIf { it.isNotBlank() } ?: breakWord(match.sport)
            val chip = if (word.equals("Half-time", ignoreCase = true)) "HT" else word
            StatusLabel(chip, "Live, $word", StatusTone.BREAK)
        }
        MatchStatus.FINISHED -> {
            val chip = when (match.clock) {
                "AET", "PEN" -> match.clock
                else -> if (match.periodLabel?.contains("OT") == true) "Final/OT" else finishedChip(match.sport)
            }
            StatusLabel(chip, "Finished", StatusTone.FINISHED)
        }
        MatchStatus.POSTPONED -> StatusLabel("Postponed", "Postponed" + reason(match), StatusTone.PROBLEM)
        MatchStatus.CANCELLED -> StatusLabel("Cancelled", "Cancelled" + reason(match), StatusTone.PROBLEM)
        MatchStatus.SUSPENDED -> StatusLabel("Suspended", "Suspended" + reason(match), StatusTone.PROBLEM)
        MatchStatus.UNKNOWN -> StatusLabel("Status unavailable", "Status unavailable", StatusTone.PROBLEM)
    }

    private fun reason(m: MatchSummary) = m.statusDetail?.let { ". $it" } ?: ""

    private fun shortPeriod(period: String): String = when {
        period.matches(Regex("Q[1-4]|OT|P[1-3]")) -> period
        period.startsWith("First") -> "Q1"
        period.startsWith("Second Quarter") -> "Q2"
        period.startsWith("Third") -> "Q3"
        period.startsWith("Fourth") -> "Q4"
        else -> period
    }

    private fun spokenProgress(sport: Sport, clock: String?, period: String?): String {
        if (sport == Sport.FOOTBALL && clock != null) {
            val minute = clock.trimEnd('\'').substringBefore('+').toIntOrNull()
            val added = clock.trimEnd('\'').substringAfter('+', "").toIntOrNull()
            if (minute != null) {
                return ordinal(minute) + " minute" + (added?.let { " plus $it added" } ?: "")
            }
        }
        return listOfNotNull(period, clock?.let { "clock $it" }).joinToString(", ").ifEmpty { "in progress" }
    }

    fun ordinal(n: Int): String {
        val suffix = if (n % 100 in 11..13) "th" else when (n % 10) {
            1 -> "st"; 2 -> "nd"; 3 -> "rd"; else -> "th"
        }
        return "$n$suffix"
    }

    /** "2 – 1", or "Score unavailable" when the feed has no score yet. */
    fun scoreText(match: MatchSummary): String? {
        val h = match.homeScore
        val a = match.awayScore
        if (h == null || a == null) return null
        return "$h – $a"
    }

    fun spokenSummary(match: MatchSummary, zone: ZoneId): String {
        val status = of(match, zone).spoken
        val score = if (match.homeScore != null && match.awayScore != null)
            "${match.home.name} ${match.homeScore}, ${match.away.name} ${match.awayScore}"
        else "${match.home.name} versus ${match.away.name}"
        val demo = if (match.isDemo) ". Demo match" else ""
        return "$score. $status$demo"
    }
}

object TimeText {
    private val dayFormat = DateTimeFormatter.ofPattern("EEE d MMM", Locale.getDefault())
    private val clock = DateTimeFormatter.ofPattern("HH:mm")

    fun localTime(instant: Instant, zone: ZoneId): String = clock.format(instant.atZone(zone))

    fun localDate(instant: Instant, zone: ZoneId): LocalDate = instant.atZone(zone).toLocalDate()

    fun dayLabel(day: LocalDate, today: LocalDate): String = when (day) {
        today -> "Today"
        today.minusDays(1) -> "Yesterday"
        today.plusDays(1) -> "Tomorrow"
        else -> dayFormat.format(day)
    }

    fun shortDay(day: LocalDate): String = day.dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.getDefault())

    /** The date strip: yesterday, today and the next [ahead] days. */
    fun dateRail(today: LocalDate, ahead: Int = 5): List<LocalDate> = (-1..ahead).map { today.plusDays(it.toLong()) }

    fun kickoff(match: MatchSummary, zone: ZoneId, today: LocalDate): String {
        val day = localDate(match.startTime, zone)
        val time = localTime(match.startTime, zone)
        return if (day == today) time else "${dayLabel(day, today)} $time"
    }

    fun ago(then: Instant, now: Instant): String {
        val secs = Duration.between(then, now).seconds
        return when {
            secs < 45 -> "just now"
            secs < 90 -> "1 min ago"
            secs < 3600 -> "${(secs / 60.0).roundToLong()} min ago"
            secs < 7200 -> "1 hour ago"
            secs < 86400 -> "${secs / 3600} hours ago"
            else -> "${secs / 86400} days ago"
        }
    }
}

object StatText {
    fun value(v: Double?, unit: String? = null): String {
        if (v == null) return UNAVAILABLE
        val number = if (abs(v - v.roundToLong()) < 1e-9) v.roundToLong().toString() else
            String.format(Locale.US, "%.2f", v).trimEnd('0').trimEnd('.')
        return if (unit == "%") "$number%" else number
    }

    /** Share of the bar for the home side, or null when either side is missing. */
    fun homeShare(line: StatLine): Float? {
        val h = line.home ?: return null
        val a = line.away ?: return null
        if (h + a <= 0.0) return 0.5f
        return (h / (h + a)).toFloat()
    }

    fun spoken(line: StatLine, home: String, away: String): String =
        "${line.label}: $home ${value(line.home, line.unit)}, $away ${value(line.away, line.unit)}"

    fun statLabel(key: String): String = when (key) {
        "appearances" -> "Appearances"
        "goals" -> "Goals"
        "assists" -> "Assists"
        "minutes" -> "Minutes"
        "yellow_cards" -> "Yellow cards"
        "expected_goals" -> "Expected goals (xG)"
        "passing_yards" -> "Passing yards"
        "touchdowns" -> "Touchdowns"
        "interceptions" -> "Interceptions"
        "scrimmage_yards" -> "Scrimmage yards"
        "field_goals" -> "Field goals"
        "tackles" -> "Tackles"
        "sacks" -> "Sacks"
        "points" -> "Points"
        "rebounds" -> "Rebounds"
        "save_pct" -> "Save %"
        "games" -> "Games"
        "runs" -> "Runs"
        "wickets" -> "Wickets"
        "strike_rate" -> "Strike rate"
        "matches_won" -> "Matches won"
        "matches_lost" -> "Matches lost"
        "aces" -> "Aces"
        "ranking" -> "Ranking"
        "scored" -> "Scored"
        else -> key.replace('_', ' ').replaceFirstChar { it.uppercase() }
    }
}

/** Sport-specific score breakdown rendered as a small table. */
data class ScoreTable(val title: String, val columns: List<String>, val home: List<String>, val away: List<String>)

object ScoreBreakdown {
    fun table(match: MatchSummary): ScoreTable? {
        val periods = match.periodScores
        if (periods.isEmpty()) return null
        fun cell(v: Int?) = v?.toString() ?: "–"
        return when (match.sport) {
            Sport.TENNIS -> ScoreTable(
                "Sets", periods.map { it.label.removePrefix("Set ") },
                periods.map { p -> cell(p.home) + (p.homeDetail?.let { "($it)" } ?: "") },
                periods.map { p -> cell(p.away) + (p.awayDetail?.let { "($it)" } ?: "") },
            )
            Sport.CRICKET -> ScoreTable(
                "Innings", periods.map { it.label },
                periods.map { it.homeDetail ?: (it.home?.toString() ?: "–") },
                periods.map { it.awayDetail ?: (it.away?.toString() ?: "–") },
            )
            else -> {
                val title = when (match.sport) {
                    Sport.FOOTBALL -> "Halves"
                    Sport.ICE_HOCKEY -> "Periods"
                    else -> "Quarters"
                }
                val total = listOf("T")
                ScoreTable(
                    title, periods.map { it.label } + total,
                    periods.map { cell(it.home) } + cell(match.homeScore),
                    periods.map { cell(it.away) } + cell(match.awayScore),
                )
            }
        }
    }
}

data class StandingsColumn(val header: String, val description: String, val value: (StandingRow) -> String)

object StandingsColumns {
    private fun n(v: Int?) = v?.toString() ?: "–"

    fun forSport(sport: Sport): List<StandingsColumn> {
        val played = StandingsColumn("P", "Played") { n(it.played) }
        val won = StandingsColumn("W", "Won") { n(it.won) }
        val lost = StandingsColumn("L", "Lost") { n(it.lost) }
        val pts = StandingsColumn("Pts", "Points") { n(it.points) }
        return when (sport) {
            Sport.FOOTBALL -> listOf(played, won, StandingsColumn("D", "Drawn") { n(it.drawn) }, lost,
                StandingsColumn("GD", "Goal difference") { r ->
                    if (r.scored == null || r.conceded == null) "–" else (r.scored - r.conceded).let { if (it > 0) "+$it" else "$it" }
                }, pts)
            Sport.ICE_HOCKEY -> listOf(played, won, lost, StandingsColumn("OTL", "Overtime losses") { n(it.drawn) }, pts)
            Sport.CRICKET -> listOf(played, won, lost, StandingsColumn("NR", "No result") { n(it.drawn) }, pts)
            Sport.BASKETBALL, Sport.AMERICAN_FOOTBALL -> listOf(won, lost,
                StandingsColumn("PCT", "Win percentage") { r ->
                    val w = r.won; val l = r.lost
                    if (w == null || l == null || w + l == 0) "–" else String.format(Locale.US, "%.3f", w.toDouble() / (w + l)).removePrefix("0")
                })
            Sport.TENNIS -> emptyList()
        }
    }
}
