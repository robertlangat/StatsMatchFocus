package com.statsmatchfocus.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class DisplayTest {
    private val nairobi = ZoneId.of("Africa/Nairobi")

    private fun match(
        status: MatchStatus,
        sport: Sport = Sport.FOOTBALL,
        clock: String? = null,
        period: String? = null,
        start: String = "2026-12-06T19:45:00Z",
        home: Int? = null,
        away: Int? = null,
        periods: List<PeriodScore> = emptyList(),
        detail: String? = null,
        original: String? = null,
    ) = MatchSummary(
        "m", sport, "c", "Comp", status, detail, Instant.parse(start), original?.let(Instant::parse), clock, period,
        null, TeamRef("h", "Home FC", "HFC"), TeamRef("a", "Away FC", "AFC"), home, away, periods, null, null, false,
    )

    @Test
    fun kickoffIsShownInDeviceTimeZone() {
        val m = match(MatchStatus.SCHEDULED, start = "2026-12-06T19:45:00Z")
        assertEquals("22:45", StatusLabels.of(m, nairobi).chip)
        assertEquals("19:45", StatusLabels.of(m, ZoneId.of("UTC")).chip)
        assertEquals("14:45", StatusLabels.of(m, ZoneId.of("America/New_York")).chip)
    }

    @Test
    fun lateKickoffMovesToTomorrowInNairobi() {
        val m = match(MatchStatus.SCHEDULED, start = "2026-12-06T22:30:00Z")
        val today = LocalDate.of(2026, 12, 6)
        assertEquals(LocalDate.of(2026, 12, 7), TimeText.localDate(m.startTime, nairobi))
        assertEquals("Tomorrow 01:30", TimeText.kickoff(m, nairobi, today))
    }

    @Test
    fun daylightSavingChangeIsHandled() {
        // 2026-03-29 01:00 UTC: London moves from GMT to BST.
        val before = match(MatchStatus.SCHEDULED, start = "2026-03-29T00:30:00Z")
        val after = match(MatchStatus.SCHEDULED, start = "2026-03-29T01:30:00Z")
        val london = ZoneId.of("Europe/London")
        assertEquals("00:30", StatusLabels.of(before, london).chip)
        assertEquals("02:30", StatusLabels.of(after, london).chip)
    }

    @Test
    fun statusesHaveTextNotJustColour() {
        assertEquals("67'", StatusLabels.of(match(MatchStatus.LIVE, clock = "67'"), nairobi).chip)
        assertEquals("Live, 67th minute", StatusLabels.of(match(MatchStatus.LIVE, clock = "67'"), nairobi).spoken)
        assertEquals("Live, 45th minute plus 2 added",
            StatusLabels.of(match(MatchStatus.LIVE, clock = "45+2'"), nairobi).spoken)
        assertEquals("HT", StatusLabels.of(match(MatchStatus.BREAK, period = "Half-time"), nairobi).chip)
        assertEquals("2nd intermission",
            StatusLabels.of(match(MatchStatus.BREAK, Sport.ICE_HOCKEY, period = "2nd intermission"), nairobi).chip)
        assertEquals("Intermission", StatusLabels.of(match(MatchStatus.BREAK, Sport.ICE_HOCKEY), nairobi).chip)
        assertEquals("FT", StatusLabels.of(match(MatchStatus.FINISHED), nairobi).chip)
        assertEquals("Final", StatusLabels.of(match(MatchStatus.FINISHED, Sport.BASKETBALL), nairobi).chip)
        val ppd = StatusLabels.of(match(MatchStatus.POSTPONED, detail = "Waterlogged pitch"), nairobi)
        assertEquals("Postponed", ppd.chip)
        assertEquals("Postponed. Waterlogged pitch", ppd.spoken)
        assertEquals(StatusTone.PROBLEM, StatusLabels.of(match(MatchStatus.CANCELLED), nairobi).tone)
        assertEquals("Q3 08:41",
            StatusLabels.of(match(MatchStatus.LIVE, Sport.AMERICAN_FOOTBALL, "08:41", "Q3"), nairobi).chip)
        val resched = match(MatchStatus.SCHEDULED, original = "2026-12-05T17:00:00Z")
        assertTrue(StatusLabels.of(resched, nairobi).spoken.startsWith("Rescheduled"))
    }

    @Test
    fun missingValuesReadAsUnavailableNotZero() {
        assertEquals("Unavailable", StatText.value(null))
        assertEquals("0", StatText.value(0.0))
        assertEquals("54%", StatText.value(54.0, "%"))
        assertEquals("1.42", StatText.value(1.42))
        assertNull(StatText.homeShare(StatLine("x", "X", 3.0, null, null)))
        assertEquals(0.75f, StatText.homeShare(StatLine("x", "X", 3.0, 1.0, null))!!, 0.001f)
        assertNull(StatusLabels.scoreText(match(MatchStatus.SCHEDULED)))
        assertEquals("2 – 1", StatusLabels.scoreText(match(MatchStatus.LIVE, home = 2, away = 1)))
    }

    @Test
    fun scoreBreakdownIsSportSpecific() {
        val tennis = match(MatchStatus.LIVE, Sport.TENNIS, periods = listOf(
            PeriodScore("Set 1", 6, 4), PeriodScore("Set 2", 7, 6, "7", "5")))
        val t = ScoreBreakdown.table(tennis)!!
        assertEquals("Sets", t.title)
        assertEquals(listOf("6", "7(7)"), t.home)
        val nfl = match(MatchStatus.LIVE, Sport.AMERICAN_FOOTBALL, home = 17, away = 14, periods = listOf(
            PeriodScore("Q1", 7, 7), PeriodScore("Q2", 10, 7)))
        assertEquals(listOf("Q1", "Q2", "T"), ScoreBreakdown.table(nfl)!!.columns)
        assertEquals(listOf("7", "10", "17"), ScoreBreakdown.table(nfl)!!.home)
        val cricket = match(MatchStatus.LIVE, Sport.CRICKET, periods = listOf(
            PeriodScore("Lions innings", 172, null, "172/5 (20 ov)", null)))
        assertEquals(listOf("172/5 (20 ov)"), ScoreBreakdown.table(cricket)!!.home)
        assertNull(ScoreBreakdown.table(match(MatchStatus.SCHEDULED)))
    }

    @Test
    fun standingsColumnsFitTheSport() {
        val row = StandingRow(1, "t", "Team", 15, 11, 2, 2, 31, 13, 35, null, null)
        assertEquals(listOf("P", "W", "D", "L", "GD", "Pts"), StandingsColumns.forSport(Sport.FOOTBALL).map { it.header })
        assertEquals("+18", StandingsColumns.forSport(Sport.FOOTBALL)[4].value(row))
        assertEquals(".846", StandingsColumns.forSport(Sport.BASKETBALL)[2].value(row))
        assertEquals("OTL", StandingsColumns.forSport(Sport.ICE_HOCKEY)[3].header)
        val unknown = row.copy(scored = null)
        assertEquals("–", StandingsColumns.forSport(Sport.FOOTBALL)[4].value(unknown))
    }

    @Test
    fun dateRailAndLabels() {
        val today = LocalDate.of(2026, 12, 6)
        val rail = TimeText.dateRail(today, 3)
        assertEquals(LocalDate.of(2026, 12, 5), rail.first())
        assertEquals(5, rail.size)
        assertEquals("Yesterday", TimeText.dayLabel(rail[0], today))
        assertEquals("Today", TimeText.dayLabel(rail[1], today))
        assertEquals("21st", StatusLabels.ordinal(21))
        assertEquals("12th", StatusLabels.ordinal(12))
    }
}
