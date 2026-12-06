package com.statsmatchfocus.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

class RulesTest {
    private val utc = ZoneId.of("UTC")
    private val now = Instant.parse("2026-12-06T12:00:00Z")

    @Test
    fun freshDataShowsOnlyACaption() {
        val ui = FreshnessRules.describe(Freshness(now.minusSeconds(20), false, null), now, null, true, now, utc)
        assertEquals("Updated 11:59", ui.caption)
        assertNull(ui.warning)
    }

    @Test
    fun offlineShowsCachedTimeAndWarning() {
        val saved = Instant.parse("2026-12-06T11:32:00Z")
        val ui = FreshnessRules.describe(Freshness(saved, false, null), saved, "timeout", true, now, utc)
        assertTrue(ui.isStale)
        assertTrue(ui.warning!!.contains("11:32"))
    }

    @Test
    fun serverStaleAndOldLiveDataAreFlagged() {
        val stale = FreshnessRules.describe(Freshness(now, true, "Data provider is temporarily unavailable"),
            now, null, false, now, utc)
        assertTrue(stale.isStale)
        val oldLive = FreshnessRules.describe(Freshness(now.minusSeconds(300), false, null), null, null, true, now, utc)
        assertTrue(oldLive.isStale)
        val oldButNothingLive = FreshnessRules.describe(Freshness(now.minusSeconds(300), false, null), null, null, false, now, utc)
        assertNull(oldButNothingLive.warning)
    }

    private fun m(id: String, home: String, away: String, status: MatchStatus = MatchStatus.SCHEDULED, start: String = "2026-12-06T15:00:00Z") =
        MatchSummary(id, Sport.FOOTBALL, "c", "C", status, null, Instant.parse(start), null, null, null, null,
            TeamRef(home, home, null), TeamRef(away, away, null), null, null, emptyList(), null, null, true)

    @Test
    fun followedCompetitionsAndTeamsComeFirst() {
        val groups = listOf(
            CompetitionGroup("a", "A", Sport.FOOTBALL, false, listOf(m("1", "x", "y"))),
            CompetitionGroup("b", "B", Sport.FOOTBALL, false, listOf(m("2", "fav", "z"))),
            CompetitionGroup("c", "C", Sport.CRICKET, false, listOf(m("3", "p", "q"))),
        )
        val follows = listOf(Follow(FollowKind.COMPETITION, "c", "C", Sport.CRICKET), Follow(FollowKind.TEAM, "fav", "Fav", Sport.FOOTBALL))
        assertEquals(listOf("c", "b", "a"), FollowRules.order(groups, follows).map { it.competitionId })
        assertTrue(FollowRules.order(groups, follows).first().followed)
        assertEquals(listOf("2"), FollowRules.yourMatches(groups, follows).map { it.id })
    }

    @Test
    fun yourMatchesPutsLiveFirstAndIncludesFollowedMatches() {
        val groups = listOf(CompetitionGroup("a", "A", Sport.FOOTBALL, false, listOf(
            m("early", "fav", "y", start = "2026-12-06T10:00:00Z"),
            m("live", "fav", "z", MatchStatus.LIVE, "2026-12-06T11:00:00Z"),
            m("single", "p", "q"),
        )))
        val follows = listOf(Follow(FollowKind.TEAM, "fav", "Fav", null), Follow(FollowKind.MATCH, "single", "P v Q", null))
        assertEquals(listOf("live", "early", "single"), FollowRules.yourMatches(groups, follows).map { it.id })
    }

    @Test
    fun liveFilterDropsEmptyGroups() {
        val groups = listOf(
            CompetitionGroup("a", "A", Sport.FOOTBALL, false, listOf(m("1", "x", "y", MatchStatus.BREAK))),
            CompetitionGroup("b", "B", Sport.FOOTBALL, false, listOf(m("2", "x", "y", MatchStatus.FINISHED))),
        )
        assertEquals(listOf("a"), FollowRules.liveOnly(groups).map { it.competitionId })
    }

    private fun alert(key: String, corrects: String? = null, match: String = "m1") = IncomingAlert(
        "goal", match, "Goal", "1-0", key, "$match:e1", corrects, "statsmatchfocus://match/$match", true)

    @Test
    fun duplicateDeliveriesAreDropped() {
        val d = AlertDeduplicator()
        assertEquals(AlertDecision.Show("m1:e1", false), d.decide(alert("k1"), true, emptySet()))
        assertEquals(AlertDecision.Drop("duplicate"), d.decide(alert("k1"), true, emptySet()))
    }

    @Test
    fun correctionReplacesTheOriginalNotification() {
        val d = AlertDeduplicator()
        d.decide(alert("m1:e1:goal"), true, emptySet())
        val decision = d.decide(alert("m1:e1:goal:retracted:2", corrects = "m1:e1:goal"), true, emptySet())
        assertEquals(AlertDecision.Show("m1:e1", true), decision)
        assertEquals(AlertDeduplicator.notificationId("m1:e1"), AlertDeduplicator.notificationId("m1:e1"))
    }

    @Test
    fun mutedOrDisabledAlertsAreDropped() {
        val d = AlertDeduplicator()
        assertTrue(d.decide(alert("k"), false, emptySet()) is AlertDecision.Drop)
        assertTrue(d.decide(alert("k2"), true, setOf("m1")) is AlertDecision.Drop)
    }

    @Test
    fun dedupMemorySurvivesRestartAndIsBounded() {
        val d = AlertDeduplicator(capacity = 3)
        listOf("a", "b", "c", "d").forEach { d.decide(alert(it), true, emptySet()) }
        assertEquals(listOf("b", "c", "d"), d.keys())
        val restored = AlertDeduplicator(capacity = 3).apply { restore(d.keys()) }
        assertTrue(restored.decide(alert("d"), true, emptySet()) is AlertDecision.Drop)
    }

    @Test
    fun alertPayloadParsing() {
        val parsed = IncomingAlert.fromData(mapOf("type" to "match_alert", "match_id" to "m1", "dedup_key" to "k",
            "title" to "Goal", "tag" to "m1:e1", "corrects_key" to "k0", "demo" to "true"))!!
        assertEquals("k0", parsed.correctsKey)
        assertTrue(parsed.isDemo)
        assertNull(IncomingAlert.fromData(mapOf("type" to "other")))
    }

    @Test
    fun alertKindsPerSport() {
        assertTrue(AlertKinds.GOAL in AlertKinds.forSport(Sport.FOOTBALL))
        assertTrue(AlertKinds.TOUCHDOWN in AlertKinds.forSport(Sport.AMERICAN_FOOTBALL))
        assertTrue(AlertKinds.RED_CARD !in AlertKinds.forSport(Sport.BASKETBALL))
    }
}
