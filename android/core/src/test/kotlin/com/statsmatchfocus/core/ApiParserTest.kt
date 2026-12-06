package com.statsmatchfocus.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.LocalDate

/** Contract tests: fixtures are real backend responses (scripts/export_contract_fixtures.py). */
class ApiParserTest {
    private fun fixture(name: String): String =
        requireNotNull(javaClass.getResource("/fixtures/$name")) { "missing fixture $name" }.readText()

    @Test
    fun scoresPageCoversAllSixSportsWithUtcInstants() {
        val page = ApiParser.scores(fixture("scores_today.json"))
        assertEquals(LocalDate.of(2026, 12, 6), page.date)
        assertEquals("Africa/Nairobi", page.timeZone)
        val sports = page.groups.map { it.sport }.toSet()
        assertEquals(Sport.entries.toSet(), sports)
        val all = page.groups.flatMap { it.matches }
        assertTrue(all.all { it.isDemo })
        assertTrue(all.any { it.status == MatchStatus.BREAK })
        assertTrue(all.any { it.status == MatchStatus.POSTPONED && it.statusDetail != null })
        assertEquals(Instant.parse("2026-12-06T11:50:00Z"), page.freshness.lastUpdated)
        assertFalse(page.freshness.stale)
        assertTrue(page.demo)
    }

    @Test
    fun footballDetailKeepsOverturnedGoalAndUnavailableStats() {
        val d = ApiParser.matchDetail(fixture("match_football_live.json"))
        assertEquals(Sport.FOOTBALL, d.summary.sport)
        assertEquals(1, d.summary.homeScore)
        assertEquals(1, d.summary.awayScore)
        val overturned = d.events.single { it.retracted }
        assertEquals("goal", overturned.type)
        assertTrue(overturned.retractionReason!!.contains("VAR"))
        val xg = d.statistics!!.single { it.key == "expected_goals" }
        assertNull(xg.home)
        assertEquals(UNAVAILABLE, StatText.value(xg.home))
        assertEquals("4-2-3-1", d.lineups!!.first { it.side == Side.HOME }.formation)
        assertTrue(d.standings!!.live)
        assertEquals(setOf("demo-fb-nbr", "demo-fb-pwc"), d.standings!!.highlightTeamIds)
        assertEquals("available", d.features["lineups"])
    }

    @Test
    fun sportSpecificDetails() {
        val tennis = ApiParser.matchDetail(fixture("match_tennis_live.json"))
        assertEquals(listOf("Set 1", "Set 2"), tennis.summary.periodScores.map { it.label })
        val cricket = ApiParser.matchDetail(fixture("match_cricket_live.json"))
        assertEquals("127/4 (16.2 ov)", cricket.summary.periodScores[1].awayDetail)
        assertNotNull(cricket.summary.situation)
        val basketball = ApiParser.matchDetail(fixture("match_basketball_break.json"))
        assertEquals(MatchStatus.BREAK, basketball.summary.status)
        assertNull("no lineups from provider -> null, not empty", basketball.lineups)
    }

    @Test
    fun commentaryMarksCancelledEntries() {
        val c = ApiParser.commentary(fixture("commentary_football.json"))
        assertEquals("licensed", c.mode)
        assertTrue(c.entries.any { it.retracted })
        assertTrue(c.entries.zipWithNext().all { (a, b) -> a.sortKey >= b.sortKey })
    }

    @Test
    fun competitionTeamPlayerSearchFeedMeta() {
        val comp = ApiParser.competitionPage(fixture("competition_football.json"))
        assertEquals("demo-fb-league", comp.competition.id)
        assertTrue(comp.standings!!.rows.isNotEmpty())
        assertEquals("goals", comp.leaders.first().category)

        val team = ApiParser.teamPage(fixture("team_football.json"))
        assertEquals("Northbridge Rovers", team.team.name)
        assertTrue(team.squad!!.isNotEmpty())
        assertTrue(team.news.all { it.sourceName.isNotBlank() && it.url.startsWith("https://") })

        val player = ApiParser.playerPage(fixture("player_football.json"))
        assertTrue(player.player.seasonStats.containsKey("expected_goals"))
        assertNull(player.player.seasonStats["expected_goals"])

        val search = ApiParser.search(fixture("search_rovers.json"))
        assertEquals("demo-fb-nbr", search.teams.first().id)

        val feed = ApiParser.feed(fixture("feed_empty.json"))
        assertFalse(feed.personalized)
        assertTrue(feed.suggestedCompetitions.isNotEmpty())

        val meta = ApiParser.meta(fixture("meta.json"))
        assertTrue(meta.demo)
        assertEquals(6, meta.sports.size)
        assertEquals(7, ApiParser.competitions(fixture("competitions.json")).size)
    }

    @Test(expected = ApiParser.ParseException::class)
    fun malformedJsonIsAParseError() {
        ApiParser.scores("<html>gateway timeout</html>")
    }
}
