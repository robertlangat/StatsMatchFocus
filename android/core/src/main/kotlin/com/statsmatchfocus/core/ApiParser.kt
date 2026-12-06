package com.statsmatchfocus.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import java.time.Instant
import java.time.LocalDate

/**
 * Parses StatsMatchFocus API responses into core models.
 *
 * Written against the JSON tree rather than generated serializers so that a
 * missing or null field degrades to "Unavailable" instead of failing the
 * whole screen, and so it can be tested with plain JVM unit tests.
 */
object ApiParser {
    private val json = Json { ignoreUnknownKeys = true }

    class ParseException(message: String, cause: Throwable? = null) : Exception(message, cause)

    private fun root(text: String): JsonObject = try {
        json.parseToJsonElement(text) as? JsonObject ?: throw ParseException("Expected a JSON object")
    } catch (e: ParseException) {
        throw e
    } catch (e: Exception) {
        throw ParseException("Malformed response", e)
    }

    // ---- JSON helpers -----------------------------------------------------

    private fun JsonObject.el(key: String): JsonElement? = this[key]?.takeUnless { it is JsonNull }
    private fun JsonObject.str(key: String): String? = (el(key) as? JsonPrimitive)?.content
    private fun JsonObject.reqStr(key: String): String = str(key) ?: throw ParseException("Missing '$key'")
    private fun JsonObject.int(key: String): Int? = (el(key) as? JsonPrimitive)?.let { it.intOrNull ?: it.doubleOrNull?.toInt() }
    private fun JsonObject.dbl(key: String): Double? = (el(key) as? JsonPrimitive)?.doubleOrNull
    private fun JsonObject.bool(key: String, default: Boolean = false): Boolean =
        (el(key) as? JsonPrimitive)?.booleanOrNull ?: default
    private fun JsonObject.obj(key: String): JsonObject? = el(key) as? JsonObject
    private fun JsonObject.arr(key: String): List<JsonObject> = (el(key) as? JsonArray)?.mapNotNull { it as? JsonObject } ?: emptyList()
    private fun JsonObject.strings(key: String): List<String> =
        (el(key) as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.takeUnless { p -> p is JsonNull }?.content } ?: emptyList()
    private fun JsonObject.instant(key: String): Instant? = str(key)?.let { runCatching { Instant.parse(it) }.getOrNull() }
    private fun JsonObject.stringMap(key: String): Map<String, String> =
        obj(key)?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeUnless { it is JsonNull }?.content?.let { k to it } }?.toMap()
            ?: emptyMap()
    private fun JsonObject.numberMap(key: String): Map<String, Double?> =
        obj(key)?.map { (k, v) -> k to (v as? JsonPrimitive)?.takeUnless { it is JsonNull }?.doubleOrNull }?.toMap()
            ?: emptyMap()

    private fun sport(o: JsonObject, key: String = "sport"): Sport =
        Sport.fromKey(o.str(key)) ?: throw ParseException("Unknown sport ${o.str(key)}")

    // ---- shared pieces -------------------------------------------------------

    fun freshness(o: JsonObject?): Freshness =
        if (o == null) Freshness.UNKNOWN else Freshness(o.instant("last_updated"), o.bool("stale"), o.str("reason"))

    private fun periodScores(o: JsonObject): List<PeriodScore> = o.arr("period_scores").map {
        PeriodScore(it.reqStr("label"), it.int("home"), it.int("away"), it.str("home_detail"), it.str("away_detail"))
    }

    fun match(o: JsonObject): MatchSummary {
        val home = o.obj("home") ?: throw ParseException("Missing home")
        val away = o.obj("away") ?: throw ParseException("Missing away")
        val score = o.obj("score")
        return MatchSummary(
            id = o.reqStr("id"),
            sport = sport(o),
            competitionId = o.reqStr("competition_id"),
            competitionName = o.str("competition_name") ?: "Competition",
            status = MatchStatus.fromKey(o.str("status")),
            statusDetail = o.str("status_detail"),
            startTime = o.instant("start_time") ?: throw ParseException("Missing start_time"),
            originalStartTime = o.instant("original_start_time"),
            clock = o.str("clock"),
            periodLabel = o.str("period_label"),
            situation = o.str("situation"),
            home = TeamRef(home.reqStr("id"), home.str("name") ?: "Unavailable", home.str("short")),
            away = TeamRef(away.reqStr("id"), away.str("name") ?: "Unavailable", away.str("short")),
            homeScore = score?.int("home"),
            awayScore = score?.int("away"),
            periodScores = periodScores(o),
            venue = o.str("venue"),
            round = o.str("round"),
            isDemo = o.bool("is_demo"),
        )
    }

    private fun side(value: String?): Side? = when (value) {
        "home" -> Side.HOME
        "away" -> Side.AWAY
        else -> null
    }

    private fun standings(o: JsonObject?): Standings? {
        if (o == null) return null
        return Standings(
            competitionId = o.str("competition_id") ?: "",
            rows = o.arr("rows").map {
                StandingRow(
                    position = it.int("position") ?: 0,
                    teamId = it.reqStr("team_id"),
                    teamName = it.str("team_name") ?: "Unavailable",
                    played = it.int("played"), won = it.int("won"), drawn = it.int("drawn"), lost = it.int("lost"),
                    scored = it.int("scored"), conceded = it.int("conceded"), points = it.int("points"),
                    form = it.str("form"), group = it.str("group"),
                )
            },
            live = o.bool("live"),
            highlightTeamIds = o.strings("highlight_team_ids").toSet(),
        )
    }

    private fun audio(o: JsonObject?): AudioSource? =
        o?.let { AudioSource(it.reqStr("url"), it.reqStr("label"), it.str("rights_holder") ?: "") }

    private fun competition(o: JsonObject) = Competition(
        id = o.reqStr("id"), sport = sport(o), name = o.reqStr("name"), country = o.str("country"),
        kind = o.str("kind") ?: "league", season = o.str("season"),
    )

    private fun team(o: JsonObject) = Team(
        id = o.reqStr("id"), sport = sport(o), name = o.reqStr("name"),
        shortName = o.str("short_name") ?: o.reqStr("name").take(3).uppercase(),
        country = o.str("country"), competitionIds = o.strings("competition_ids"),
    )

    private fun player(o: JsonObject) = Player(
        id = o.reqStr("id"), sport = sport(o), name = o.reqStr("name"), teamId = o.str("team_id"),
        position = o.str("position"), nationality = o.str("nationality"), shirtNumber = o.int("shirt_number"),
        birthYear = o.int("birth_year"), seasonStats = o.numberMap("season_stats"),
    )

    private fun news(o: JsonObject) = NewsItem(
        id = o.reqStr("id"), title = o.reqStr("title"), summary = o.str("summary"),
        sourceName = o.reqStr("source_name"), url = o.reqStr("url"),
        publishedAt = o.instant("published_at") ?: throw ParseException("Missing published_at"),
        kind = o.str("kind") ?: "headline", teamIds = o.strings("team_ids"),
        competitionIds = o.strings("competition_ids"), sport = Sport.fromKey(o.str("sport")),
        isDemo = o.bool("is_demo"), relevant = o.bool("relevant"),
    )

    // ---- endpoints -------------------------------------------------------------

    fun scores(text: String): ScoresPage {
        val o = root(text)
        return ScoresPage(
            date = LocalDate.parse(o.reqStr("date")),
            timeZone = o.str("tz") ?: "UTC",
            groups = o.arr("groups").map { g ->
                val c = g.obj("competition") ?: throw ParseException("Missing competition")
                CompetitionGroup(c.reqStr("id"), c.str("name") ?: "Competition", sport(c), g.bool("followed"),
                    g.arr("matches").map(::match))
            },
            liveCount = o.int("live_count") ?: 0,
            freshness = freshness(o.obj("freshness")),
            demo = o.bool("demo"),
        )
    }

    fun matchDetail(text: String): MatchDetail {
        val o = root(text)
        return MatchDetail(
            summary = match(o),
            events = o.arr("events").map {
                MatchEvent(
                    id = it.reqStr("id"), type = it.reqStr("type"), side = side(it.str("side")),
                    clock = it.str("clock"), sortKey = it.int("sort_key") ?: 0, playerName = it.str("player_name"),
                    assistName = it.str("assist_player_name"), detail = it.str("detail"), points = it.int("points"),
                    retracted = it.bool("retracted"), retractionReason = it.str("retraction_reason"),
                )
            },
            statistics = (o.el("statistics") as? JsonArray)?.mapNotNull { it as? JsonObject }?.map {
                StatLine(it.reqStr("key"), it.str("label") ?: it.reqStr("key"), it.dbl("home"), it.dbl("away"), it.str("unit"))
            },
            lineups = (o.el("lineups") as? JsonArray)?.mapNotNull { it as? JsonObject }?.map { l ->
                fun players(key: String) = l.arr(key).map {
                    LineupPlayer(it.str("player_id"), it.str("name") ?: "Unavailable", it.int("number"),
                        it.str("position"), it.bool("captain"))
                }
                Lineup(side(l.str("side")) ?: Side.HOME, l.str("formation"), players("starters"), players("bench"),
                    l.str("coach"), l.bool("confirmed"))
            },
            standings = standings(o.obj("standings")),
            highlights = o.arr("highlights").map {
                Highlight(it.reqStr("id"), it.reqStr("title"), it.reqStr("url"), it.str("rights_holder") ?: "", it.str("kind") ?: "link")
            },
            audio = audio(o.obj("audio")),
            commentaryAvailable = o.bool("commentary_available"),
            features = o.stringMap("features"),
            freshness = freshness(o.obj("freshness")),
        )
    }

    fun commentary(text: String): CommentaryPage {
        val o = root(text)
        return CommentaryPage(
            matchId = o.reqStr("match_id"),
            mode = o.str("mode") ?: "derived",
            sourceLabel = o.str("source_label") ?: "",
            entries = o.arr("entries").map {
                CommentaryEntry(it.reqStr("id"), it.str("clock"), it.int("sort_key") ?: 0, it.reqStr("text"),
                    it.str("source") ?: "", it.bool("retracted"))
            },
            audio = audio(o.obj("audio")),
            freshness = freshness(o.obj("freshness")),
        )
    }

    fun competitionPage(text: String): CompetitionPage {
        val o = root(text)
        return CompetitionPage(
            competition = competition(o.obj("competition") ?: throw ParseException("Missing competition")),
            fixtures = o.arr("fixtures").map(::match),
            results = o.arr("results").map(::match),
            standings = standings(o.obj("standings")),
            leaders = o.arr("leaders").map { l ->
                Leaders(l.reqStr("category"), l.str("label") ?: l.reqStr("category"), l.arr("entries").map {
                    LeaderEntry(it.int("rank") ?: 0, it.str("player_id"), it.str("player_name") ?: "Unavailable",
                        it.str("team_name"), it.dbl("value"))
                })
            },
            features = o.stringMap("features"),
            freshness = freshness(o.obj("freshness")),
        )
    }

    fun teamPage(text: String): TeamPage {
        val o = root(text)
        return TeamPage(
            team = team(o.obj("team") ?: throw ParseException("Missing team")),
            upcoming = o.arr("upcoming").map(::match),
            recent = o.arr("recent").map(::match),
            standings = standings(o.obj("standings")),
            squad = (o.el("squad") as? JsonArray)?.mapNotNull { it as? JsonObject }?.map(::player),
            news = o.arr("news").map(::news),
            freshness = freshness(o.obj("freshness")),
        )
    }

    fun playerPage(text: String): PlayerPage {
        val o = root(text)
        return PlayerPage(
            player = player(o.obj("player") ?: throw ParseException("Missing player")),
            teamName = o.str("team_name"),
            performances = o.arr("recent_performances").map {
                Performance(it.reqStr("match_id"), it.instant("date_utc") ?: Instant.EPOCH, it.str("opponent") ?: "",
                    it.numberMap("stats"), it.str("summary") ?: "")
            },
        )
    }

    fun search(text: String): SearchResults {
        val o = root(text)
        return SearchResults(o.str("query") ?: "", o.arr("competitions").map(::competition),
            o.arr("teams").map(::team), o.arr("players").map(::player))
    }

    fun feed(text: String): FeedPage {
        val o = root(text)
        return FeedPage(
            personalized = o.bool("personalized"),
            items = o.arr("items").map(::news),
            suggestedCompetitions = o.obj("suggestions")?.arr("competitions")?.map(::competition) ?: emptyList(),
            demo = o.bool("demo"),
        )
    }

    fun competitions(text: String): List<Competition> = root(text).arr("competitions").map(::competition)

    fun meta(text: String): Meta {
        val o = root(text)
        return Meta(
            mode = o.str("mode") ?: "unknown", provider = o.str("provider") ?: "unknown", demo = o.bool("demo"),
            sports = o.arr("sports").mapNotNull { s ->
                Sport.fromKey(s.str("sport"))?.let { SportAvailability(it, s.bool("available"), s.stringMap("features"), s.str("notes")) }
            },
        )
    }
}
