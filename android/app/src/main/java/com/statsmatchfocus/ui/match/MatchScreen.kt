package com.statsmatchfocus.ui.match

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.ScrollableTabRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.statsmatchfocus.R
import com.statsmatchfocus.core.CommentaryPage
import com.statsmatchfocus.core.FreshnessRules
import com.statsmatchfocus.core.Lineup
import com.statsmatchfocus.core.MatchDetail
import com.statsmatchfocus.core.MatchEvent
import com.statsmatchfocus.core.ScoreBreakdown
import com.statsmatchfocus.core.Side
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.core.StatLine
import com.statsmatchfocus.core.StatText
import com.statsmatchfocus.core.Standings
import com.statsmatchfocus.core.StandingsColumns
import com.statsmatchfocus.core.StatusLabels
import com.statsmatchfocus.core.TeamRef
import com.statsmatchfocus.core.TimeText
import com.statsmatchfocus.core.UNAVAILABLE
import com.statsmatchfocus.ui.components.DemoTag
import com.statsmatchfocus.ui.components.EmptyState
import com.statsmatchfocus.ui.components.ErrorState
import com.statsmatchfocus.ui.components.FollowToggle
import com.statsmatchfocus.ui.components.FreshnessBar
import com.statsmatchfocus.ui.components.LiveRefreshEffect
import com.statsmatchfocus.ui.components.Loading
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.StatusChip
import com.statsmatchfocus.ui.components.TeamBadge
import com.statsmatchfocus.ui.components.rememberEnableAlerts
import com.statsmatchfocus.ui.components.rememberGraph
import com.statsmatchfocus.ui.theme.BigScoreStyle
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

private enum class MatchTab(val title: String) { SUMMARY("Summary"), STATS("Stats"), LINEUPS("Lineups"), TABLE("Table"), COMMENTARY("Commentary") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MatchScreen(
    matchId: String,
    onBack: () -> Unit,
    onOpenTeam: (String) -> Unit,
    onOpenCompetition: (String) -> Unit,
) {
    val graph = rememberGraph()
    val context = LocalContext.current
    val vm: MatchViewModel = viewModel(key = "match-$matchId",
        factory = MatchViewModel.factory(graph, matchId) { CommentaryReader(context) })
    val state by vm.state.collectAsStateWithLifecycle()
    val zone = remember { ZoneId.systemDefault() }
    val enableAlerts = rememberEnableAlerts(graph)
    val detail = state.detail
    val live = detail?.summary?.status?.isActive == true

    LiveRefreshEffect(enabled = live, intervalMillis = 15_000) { vm.refresh() }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(detail?.summary?.competitionName ?: "Match", maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.clickable(enabled = detail != null, role = Role.Button) {
                            detail?.let { onOpenCompetition(it.summary.competitionId) }
                        })
                },
                navigationIcon = {
                    IconButton(onClick = onBack) { Icon(painterResource(R.drawable.ic_back), contentDescription = "Back") }
                },
                actions = {
                    if (detail != null) {
                        FollowToggle(state.followingMatch, "this match") {
                            if (!state.followingMatch && !state.alertsEnabled) enableAlerts()
                            vm.toggleFollowMatch()
                        }
                        IconButton(onClick = { vm.setMuted(!state.muted) }) {
                            Icon(
                                painterResource(if (state.muted) R.drawable.ic_bell_off else R.drawable.ic_bell),
                                contentDescription = if (state.muted) "Unmute alerts for this match" else "Mute alerts for this match",
                            )
                        }
                    }
                },
            )
        },
    ) { padding ->
        Box(Modifier.padding(padding).fillMaxSize()) {
            when {
                detail == null && state.loading -> Loading()
                detail == null -> ErrorState(state.error ?: "Match unavailable") { vm.refresh() }
                else -> MatchContent(detail, state, zone, vm, onOpenTeam)
            }
        }
    }
}

@Composable
private fun MatchContent(detail: MatchDetail, state: MatchUiState, zone: ZoneId, vm: MatchViewModel, onOpenTeam: (String) -> Unit) {
    val tabs = buildList {
        add(MatchTab.SUMMARY)
        if (detail.statistics != null || detail.features["statistics"] != "unavailable") add(MatchTab.STATS)
        if (detail.summary.sport == Sport.FOOTBALL || detail.lineups != null) add(MatchTab.LINEUPS)
        if (detail.standings != null) add(MatchTab.TABLE)
        add(MatchTab.COMMENTARY)
    }
    var selected by rememberSaveable { mutableIntStateOf(0) }
    val tab = tabs.getOrElse(selected) { MatchTab.SUMMARY }
    LaunchedEffect(tab) { if (tab == MatchTab.COMMENTARY && state.commentary == null) vm.loadCommentary() }
    val freshness = FreshnessRules.describe(detail.freshness, state.savedAt, state.error, detail.summary.status.isActive,
        Instant.now(), zone, liveMaxAgeSeconds = 60)

    LazyColumn(Modifier.fillMaxSize()) {
        item { FreshnessBar(freshness) }
        item { MatchHeader(detail, zone, state.followedTeams, onOpenTeam, vm::toggleFollowTeam) }
        item {
            ScrollableTabRow(selectedTabIndex = tabs.indexOf(tab), edgePadding = 8.dp) {
                tabs.forEachIndexed { i, t -> Tab(selected = t == tab, onClick = { selected = i }, text = { Text(t.title) }) }
            }
        }
        when (tab) {
            MatchTab.SUMMARY -> summaryTab(detail)
            MatchTab.STATS -> statsTab(detail)
            MatchTab.LINEUPS -> lineupsTab(detail)
            MatchTab.TABLE -> detail.standings?.let { tableTab(it, detail.summary.sport) }
            MatchTab.COMMENTARY -> commentaryTab(state.commentary, state.commentaryError, vm)
        }
    }
}

@Composable
private fun MatchHeader(
    detail: MatchDetail,
    zone: ZoneId,
    followedTeams: Set<String>,
    onOpenTeam: (String) -> Unit,
    onFollowTeam: (TeamRef) -> Unit,
) {
    val m = detail.summary
    val label = StatusLabels.of(m, zone)
    val today = LocalDate.now(zone)
    Column(Modifier.fillMaxWidth().padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusChip(label)
            m.periodLabel?.takeIf { m.status.isActive && it != label.chip }?.let {
                Spacer(Modifier.width(8.dp))
                Text(it, style = MaterialTheme.typography.labelLarge)
            }
            if (m.isDemo) {
                Spacer(Modifier.width(8.dp))
                DemoTag()
            }
        }
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            TeamColumn(m.home, Modifier.weight(1f), m.home.id in followedTeams, onOpenTeam, onFollowTeam)
            val score = StatusLabels.scoreText(m)
            Text(
                score ?: "v",
                style = BigScoreStyle,
                modifier = Modifier.padding(horizontal = 12.dp).semantics {
                    contentDescription = if (score != null) "${m.home.name} ${m.homeScore}, ${m.away.name} ${m.awayScore}"
                    else "Score unavailable"
                },
            )
            TeamColumn(m.away, Modifier.weight(1f), m.away.id in followedTeams, onOpenTeam, onFollowTeam)
        }
        m.situation?.takeIf { m.status.isActive }?.let {
            Text(it, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 8.dp))
        }
        m.statusDetail?.let { Text(it, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center,
            modifier = Modifier.padding(top = 8.dp)) }
        val kickoff = "Starts ${TimeText.kickoff(m, zone, today)} (your time)"
        Text(kickoff, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 8.dp))
        m.originalStartTime?.let { original ->
            Text("Originally ${TimeText.kickoff(m.copy(startTime = original), zone, today)}",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        listOfNotNull(m.round, m.venue).takeIf { it.isNotEmpty() }?.let {
            Text(it.joinToString(" · "), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun TeamColumn(team: TeamRef, modifier: Modifier, following: Boolean, onOpen: (String) -> Unit, onFollow: (TeamRef) -> Unit) {
    Column(modifier.clickable(role = Role.Button, onClickLabel = "Open team page") { onOpen(team.id) },
        horizontalAlignment = Alignment.CenterHorizontally) {
        TeamBadge(team.id, team.short, team.name, 44)
        Text(team.name, style = MaterialTheme.typography.titleSmall, textAlign = TextAlign.Center, maxLines = 2,
            modifier = Modifier.padding(top = 4.dp))
        FollowToggle(following, team.name) { onFollow(team) }
    }
}

// ---------------------------------------------------------------- tabs

private fun LazyListScope.summaryTab(detail: MatchDetail) {
    ScoreBreakdown.table(detail.summary)?.let { table ->
        item { SectionHeader(table.title) }
        item {
            Column(Modifier.padding(horizontal = 16.dp)) {
                Row { Spacer(Modifier.width(72.dp)); table.columns.forEach { HeaderCell(it) } }
                Row { BodyCell(detail.summary.home.short ?: detail.summary.home.name, 72); table.home.forEach { BodyCell(it) } }
                Row { BodyCell(detail.summary.away.short ?: detail.summary.away.name, 72); table.away.forEach { BodyCell(it) } }
            }
        }
    }
    if (detail.audio != null || detail.highlights.isNotEmpty()) {
        item { SectionHeader("Watch and listen") }
        detail.audio?.let { audio -> item { ExternalLink("Listen: ${audio.label}", "Audio from ${audio.rightsHolder}", audio.url) } }
        items(detail.highlights, key = { it.id }) { h -> ExternalLink(h.title, "Provided by ${h.rightsHolder}", h.url) }
    }
    item { SectionHeader("Timeline") }
    if (detail.events.isEmpty()) {
        item { Text(if (detail.features["events"] == "unavailable") "Event timeline is unavailable for this competition."
            else "No events yet.", Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
    items(detail.events.sortedByDescending { it.sortKey }, key = { it.id }) { EventRow(it, detail) }
}

@Composable
private fun HeaderCell(text: String) =
    Text(text, Modifier.width(44.dp), style = MaterialTheme.typography.labelSmall, textAlign = TextAlign.Center)

@Composable
private fun BodyCell(text: String, width: Int = 44) =
    Text(text, Modifier.width(width.dp).padding(vertical = 4.dp), style = MaterialTheme.typography.bodyMedium,
        textAlign = if (width == 44) TextAlign.Center else TextAlign.Start, maxLines = 1, overflow = TextOverflow.Ellipsis)

private fun eventLabel(type: String): String = when (type) {
    "goal" -> "GOAL"; "own_goal" -> "OG"; "penalty_goal" -> "PEN"; "power_play_goal" -> "PPG"
    "yellow_card" -> "YC"; "red_card" -> "RC"; "substitution" -> "SUB"; "var_decision" -> "VAR"
    "touchdown" -> "TD"; "field_goal" -> "FG"; "extra_point" -> "XP"; "two_point_conversion" -> "2PT"; "safety" -> "SF"
    "wicket" -> "WKT"; "match_start" -> "KO"; "match_end" -> "END"; "period_end" -> "END"; "period_start" -> "START"
    else -> type.take(4).uppercase()
}

private fun eventName(type: String): String = when (type) {
    "goal" -> "Goal"; "own_goal" -> "Own goal"; "penalty_goal" -> "Penalty goal"; "power_play_goal" -> "Power-play goal"
    "yellow_card" -> "Yellow card"; "red_card" -> "Red card"; "substitution" -> "Substitution"; "var_decision" -> "VAR decision"
    "touchdown" -> "Touchdown"; "field_goal" -> "Field goal"; "extra_point" -> "Extra point"; "safety" -> "Safety"
    "wicket" -> "Wicket"; "match_start" -> "Match started"; "match_end" -> "Match ended"; "period_end" -> "End of period"
    else -> type.replace('_', ' ').replaceFirstChar { it.uppercase() }
}

@Composable
private fun EventRow(e: MatchEvent, detail: MatchDetail) {
    val team = when (e.side) { Side.HOME -> detail.summary.home.name; Side.AWAY -> detail.summary.away.name; null -> null }
    val description = listOfNotNull(e.clock, eventName(e.type), team, e.playerName, e.assistName?.let { "assist $it" },
        e.detail, if (e.retracted) "Cancelled: ${e.retractionReason ?: "removed by official feed"}" else null).joinToString(", ")
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).semantics(mergeDescendants = true) {
            contentDescription = description
        },
        verticalAlignment = Alignment.Top,
    ) {
        Text(e.clock ?: "", Modifier.width(64.dp), style = MaterialTheme.typography.labelLarge)
        Surface(
            color = if (e.type in setOf("red_card")) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(4.dp),
        ) { Text(eventLabel(e.type), Modifier.padding(horizontal = 6.dp, vertical = 2.dp), style = MaterialTheme.typography.labelSmall) }
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            val decoration = if (e.retracted) TextDecoration.LineThrough else TextDecoration.None
            Text(listOfNotNull(e.playerName ?: eventName(e.type), team?.let { "($it)" }).joinToString(" "),
                style = MaterialTheme.typography.bodyMedium, textDecoration = decoration)
            e.assistName?.let { Text("Assist: $it", style = MaterialTheme.typography.bodySmall, textDecoration = decoration) }
            e.detail?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            if (e.retracted) {
                Text("Cancelled – ${e.retractionReason ?: "removed by the official feed"}",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

private fun LazyListScope.statsTab(detail: MatchDetail) {
    val stats = detail.statistics
    if (stats == null) {
        item { EmptyState("Statistics unavailable", "The data provider has no statistics for this match.") }
        return
    }
    item {
        Row(Modifier.fillMaxWidth().padding(16.dp)) {
            Text(detail.summary.home.name, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
            Text(detail.summary.away.name, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.End)
        }
    }
    items(stats, key = { it.key }) { StatRow(it, detail.summary.home.name, detail.summary.away.name) }
}

@Composable
private fun StatRow(line: StatLine, home: String, away: String) {
    val share = StatText.homeShare(line)
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).semantics(mergeDescendants = true) {
        contentDescription = StatText.spoken(line, home, away)
    }) {
        Row {
            Text(StatText.value(line.home, line.unit), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                color = if (line.home == null) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
            Text(line.label, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
            Text(StatText.value(line.away, line.unit), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                textAlign = TextAlign.End,
                color = if (line.away == null) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
        }
        if (share != null) {
            Row(Modifier.fillMaxWidth().height(6.dp).padding(top = 2.dp).clip(RoundedCornerShape(3.dp))) {
                if (share > 0f) Box(Modifier.weight(share).fillMaxHeight().background(MaterialTheme.colorScheme.primary))
                if (share < 1f) Box(Modifier.weight(1f - share).fillMaxHeight().background(MaterialTheme.colorScheme.outline))
            }
        }
    }
}

private fun LazyListScope.lineupsTab(detail: MatchDetail) {
    val lineups = detail.lineups
    if (lineups == null) {
        item { EmptyState("Lineups unavailable", "Lineups have not been published for this match, or the provider does not supply them.") }
        return
    }
    lineups.sortedBy { it.side }.forEach { lineup ->
        item(key = "lineup-${lineup.side}") { LineupBlock(lineup, if (lineup.side == Side.HOME) detail.summary.home.name else detail.summary.away.name) }
    }
}

@Composable
private fun LineupBlock(lineup: Lineup, teamName: String) {
    Column(Modifier.fillMaxWidth().padding(16.dp)) {
        Text(teamName, style = MaterialTheme.typography.titleMedium)
        Text("Formation: ${lineup.formation ?: UNAVAILABLE}" + if (!lineup.confirmed) " · Predicted" else "",
            style = MaterialTheme.typography.bodySmall)
        Spacer(Modifier.height(8.dp))
        lineup.starters.forEach { p ->
            Text("${p.number ?: "–"}  ${p.name}${if (p.captain) " (C)" else ""}  ${p.position ?: ""}",
                style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(vertical = 2.dp))
        }
        if (lineup.bench.isNotEmpty()) {
            Text("Substitutes", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 8.dp))
            lineup.bench.forEach { p -> Text("${p.number ?: "–"}  ${p.name}", style = MaterialTheme.typography.bodySmall) }
        }
        Text("Coach: ${lineup.coach ?: UNAVAILABLE}", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 8.dp))
        HorizontalDivider(Modifier.padding(top = 12.dp))
    }
}

fun LazyListScope.tableTab(standings: Standings, sport: Sport, onOpenTeam: ((String) -> Unit)? = null) {
    val columns = StandingsColumns.forSport(sport)
    if (standings.live) {
        item { Text("Live table – includes matches in progress", Modifier.padding(16.dp), style = MaterialTheme.typography.labelLarge) }
    }
    item {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
            Text("#", Modifier.width(28.dp), style = MaterialTheme.typography.labelSmall)
            Text("Team", Modifier.weight(1f), style = MaterialTheme.typography.labelSmall)
            columns.forEach { Text(it.header, Modifier.widthIn(min = 36.dp).semantics { contentDescription = it.description },
                style = MaterialTheme.typography.labelSmall, textAlign = TextAlign.End) }
        }
    }
    items(standings.rows, key = { "row-" + it.teamId + it.group }) { row ->
        val highlight = row.teamId in standings.highlightTeamIds
        Row(
            Modifier.fillMaxWidth()
                .background(if (highlight) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.background)
                .clickable(enabled = onOpenTeam != null, role = Role.Button) { onOpenTeam?.invoke(row.teamId) }
                .padding(horizontal = 16.dp, vertical = 10.dp)
                .semantics(mergeDescendants = true) {
                    contentDescription = "Position ${row.position}, ${row.teamName}, " +
                        columns.joinToString(", ") { "${it.description} ${it.value(row)}" }
                },
        ) {
            Text("${row.position}", Modifier.width(28.dp), style = MaterialTheme.typography.bodyMedium)
            Text(row.teamName, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, maxLines = 1,
                overflow = TextOverflow.Ellipsis, fontWeight = if (highlight) FontWeight.Bold else FontWeight.Normal)
            columns.forEach { Text(it.value(row), Modifier.widthIn(min = 36.dp), style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.End) }
        }
    }
}

private fun LazyListScope.commentaryTab(page: CommentaryPage?, error: String?, vm: MatchViewModel) {
    if (page == null) {
        item { if (error != null) ErrorState(error) { vm.loadCommentary() } else Loading() }
        return
    }
    item {
        Column(Modifier.padding(16.dp)) {
            Text(if (page.mode == "licensed") "Text commentary" else "Match updates",
                style = MaterialTheme.typography.titleMedium)
            Text("Source: ${page.sourceLabel}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            page.audio?.let { audio ->
                ExternalLink("Listen: ${audio.label}", "Authorised audio from ${audio.rightsHolder}", audio.url)
            }
            if (page.entries.isNotEmpty()) ReadAloudControls(vm)
        }
    }
    if (page.entries.isEmpty()) {
        item { EmptyState("No commentary for this match", "There is no commentary feed for this match. The event timeline on the Summary tab is still available.") }
    }
    items(page.entries, key = { it.id }) { e ->
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(e.clock ?: "", Modifier.width(56.dp), style = MaterialTheme.typography.labelLarge)
            Column(Modifier.weight(1f)) {
                Text(e.text, style = MaterialTheme.typography.bodyMedium,
                    textDecoration = if (e.retracted) TextDecoration.LineThrough else TextDecoration.None)
                if (e.retracted) Text("Later cancelled", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun ReadAloudControls(vm: MatchViewModel) {
    val ready by vm.reader.ready.collectAsStateWithLifecycle()
    val speaking by vm.reader.speaking.collectAsStateWithLifecycle()
    Column(Modifier.padding(top = 8.dp)) {
        OutlinedButton(onClick = { if (speaking) vm.stopReading() else vm.readAloud() }, enabled = ready) {
            Icon(painterResource(if (speaking) R.drawable.ic_stop else R.drawable.ic_speaker), contentDescription = null)
            Spacer(Modifier.width(8.dp))
            Text(if (speaking) "Stop reading" else "Read aloud (device text-to-speech)")
        }
        Text(
            if (ready) "Uses your phone's text-to-speech voice to read the updates above. Not a broadcast."
            else "Text-to-speech is not available on this device.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun ExternalLink(title: String, subtitle: String, url: String) {
    val context = LocalContext.current
    TextButton(onClick = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } },
        modifier = Modifier.fillMaxWidth()) {
        Icon(painterResource(R.drawable.ic_open), contentDescription = null)
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyMedium)
            Text(subtitle, style = MaterialTheme.typography.bodySmall)
        }
    }
}
