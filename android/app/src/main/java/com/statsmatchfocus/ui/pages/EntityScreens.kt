package com.statsmatchfocus.ui.pages

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.ScrollableTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.ViewModelProvider
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.R
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.FreshnessRules
import com.statsmatchfocus.core.MatchSummary
import com.statsmatchfocus.core.NewsItem
import com.statsmatchfocus.core.StatText
import com.statsmatchfocus.core.TimeText
import com.statsmatchfocus.data.Loaded
import com.statsmatchfocus.ui.components.ErrorState
import com.statsmatchfocus.ui.components.FollowToggle
import com.statsmatchfocus.ui.components.FreshnessBar
import com.statsmatchfocus.ui.components.Loading
import com.statsmatchfocus.ui.components.MatchRow
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.TeamBadge
import com.statsmatchfocus.ui.components.ValueText
import com.statsmatchfocus.ui.components.rememberGraph
import com.statsmatchfocus.ui.match.tableTab
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** Loads one page of type [T] with cache fallback; shared by competition, team and player pages. */
class PageViewModel<T>(private val load: suspend () -> Loaded<T>) : ViewModel() {
    private val _state = MutableStateFlow<Loaded<T>?>(null)
    val state: StateFlow<Loaded<T>?> = _state.asStateFlow()

    init { refresh() }

    fun refresh() = viewModelScope.launch {
        val result = load()
        val previous = _state.value
        _state.value = if (result.data == null && previous?.data != null) previous.copy(error = result.error) else result
    }

    companion object {
        fun <T> factory(load: suspend () -> Loaded<T>): ViewModelProvider.Factory = object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <VM : ViewModel> create(modelClass: Class<VM>): VM = PageViewModel(load) as VM
        }
    }
}

@Composable
private fun rememberFollowState(graph: AppGraph): Set<Pair<FollowKind, String>> {
    val follows by graph.follows.follows.collectAsStateWithLifecycle(initialValue = emptyList())
    return follows.map { it.kind to it.id }.toSet()
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PageScaffold(title: String, onBack: () -> Unit, actions: @Composable () -> Unit = {}, content: @Composable () -> Unit) {
    Scaffold(topBar = {
        TopAppBar(
            title = { Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
            navigationIcon = { IconButton(onClick = onBack) { Icon(painterResource(R.drawable.ic_back), contentDescription = "Back") } },
            actions = { actions() },
        )
    }) { padding -> Box(Modifier.padding(padding).fillMaxSize()) { content() } }
}

private fun LazyListScope.matchList(title: String, matches: List<MatchSummary>, empty: String, onOpenMatch: (String) -> Unit) {
    val zone = ZoneId.systemDefault()
    val today = LocalDate.now(zone)
    item(key = "h-$title") { SectionHeader(title) }
    if (matches.isEmpty()) item(key = "e-$title") { Text(empty, Modifier.padding(16.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
    items(matches, key = { "$title-${it.id}" }) { MatchRow(it, zone, today, { onOpenMatch(it.id) }) }
}

// ---------------------------------------------------------------- competition

@Composable
fun CompetitionScreen(id: String, onBack: () -> Unit, onOpenMatch: (String) -> Unit, onOpenTeam: (String) -> Unit, onOpenPlayer: (String) -> Unit) {
    val graph = rememberGraph()
    val vm: PageViewModel<com.statsmatchfocus.core.CompetitionPage> =
        viewModel(key = "comp-$id", factory = PageViewModel.factory { graph.sports.competition(id) })
    val loaded by vm.state.collectAsStateWithLifecycle()
    val followed = rememberFollowState(graph)
    val scope = rememberCoroutineScope()
    val page = loaded?.data
    var tab by rememberSaveable { mutableIntStateOf(0) }
    PageScaffold(page?.competition?.name ?: "Competition", onBack, actions = {
        page?.let { p ->
            FollowToggle((FollowKind.COMPETITION to id) in followed, p.competition.name) {
                scope.launch { graph.follows.toggle(Follow(FollowKind.COMPETITION, id, p.competition.name, p.competition.sport)) }
            }
        }
    }) {
        when {
            loaded == null -> Loading()
            page == null -> ErrorState(loaded?.error ?: "Unavailable") { vm.refresh() }
            else -> {
                val tabs = listOf("Fixtures", "Results", "Table", "Leaders")
                LazyColumn(Modifier.fillMaxSize()) {
                    item {
                        FreshnessBar(FreshnessRules.describe(page.freshness, loaded?.savedAt, loaded?.error,
                            page.fixtures.any { it.status.isActive }, Instant.now(), ZoneId.systemDefault()))
                    }
                    item {
                        ScrollableTabRow(selectedTabIndex = tab, edgePadding = 8.dp) {
                            tabs.forEachIndexed { i, t -> Tab(selected = tab == i, onClick = { tab = i }, text = { Text(t) }) }
                        }
                    }
                    when (tab) {
                        0 -> matchList("Fixtures", page.fixtures, "No upcoming fixtures in the next two weeks.", onOpenMatch)
                        1 -> matchList("Results", page.results, "No results in the last two weeks.", onOpenMatch)
                        2 -> {
                            val standings = page.standings
                            if (standings == null) item { Text("No table for this competition.", Modifier.padding(16.dp)) }
                            else tableTab(standings, page.competition.sport, onOpenTeam)
                        }
                        else -> {
                            if (page.leaders.isEmpty()) item { Text("Leaders are unavailable for this competition.", Modifier.padding(16.dp)) }
                            page.leaders.forEach { board ->
                                item(key = "lh-" + board.category) { SectionHeader(board.label) }
                                items(board.entries, key = { board.category + "-" + it.rank + "-" + it.playerName }) { e ->
                                    ListItem(
                                        headlineContent = { Text("${e.rank}. ${e.playerName}") },
                                        supportingContent = { e.teamName?.let { Text(it) } },
                                        trailingContent = { ValueText(StatText.value(e.value)) },
                                        modifier = Modifier.clickable(enabled = e.playerId != null, role = Role.Button) {
                                            e.playerId?.let(onOpenPlayer)
                                        },
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------- team

@Composable
fun TeamScreen(id: String, onBack: () -> Unit, onOpenMatch: (String) -> Unit, onOpenPlayer: (String) -> Unit, onOpenTeam: (String) -> Unit) {
    val graph = rememberGraph()
    val vm: PageViewModel<com.statsmatchfocus.core.TeamPage> =
        viewModel(key = "team-$id", factory = PageViewModel.factory { graph.sports.team(id) })
    val loaded by vm.state.collectAsStateWithLifecycle()
    val followed = rememberFollowState(graph)
    val scope = rememberCoroutineScope()
    val page = loaded?.data
    PageScaffold(page?.team?.name ?: "Team", onBack, actions = {
        page?.let { p ->
            FollowToggle((FollowKind.TEAM to id) in followed, p.team.name) {
                scope.launch { graph.follows.toggle(Follow(FollowKind.TEAM, id, p.team.name, p.team.sport)) }
            }
        }
    }) {
        when {
            loaded == null -> Loading()
            page == null -> ErrorState(loaded?.error ?: "Unavailable") { vm.refresh() }
            else -> LazyColumn(Modifier.fillMaxSize()) {
                item {
                    Row(Modifier.padding(16.dp)) {
                        TeamBadge(page.team.id, page.team.shortName, page.team.name, 56)
                        Column(Modifier.padding(start = 12.dp)) {
                            Text(page.team.name, style = MaterialTheme.typography.headlineSmall)
                            Text(listOfNotNull(page.team.sport.label, page.team.country).joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                item {
                    FreshnessBar(FreshnessRules.describe(page.freshness, loaded?.savedAt, loaded?.error,
                        page.upcoming.any { it.status.isActive }, Instant.now(), ZoneId.systemDefault()))
                }
                matchList("Next matches", page.upcoming, "No fixtures scheduled in the next 30 days.", onOpenMatch)
                matchList("Recent results", page.recent, "No results in the last 30 days.", onOpenMatch)
                page.standings?.let { s ->
                    item { SectionHeader("Table") }
                    tableTab(s, page.team.sport, onOpenTeam)
                }
                item { SectionHeader("Squad and player statistics") }
                val squad = page.squad
                if (squad == null) item { Text("Squad information is unavailable.", Modifier.padding(16.dp)) }
                else items(squad, key = { "sq-" + it.id }) { p ->
                    val headline = p.seasonStats.entries.firstOrNull()?.let { (k, v) -> "${StatText.statLabel(k)}: ${StatText.value(v)}" }
                    ListItem(
                        headlineContent = { Text(listOfNotNull(p.shirtNumber?.toString(), p.name).joinToString("  ")) },
                        supportingContent = { Text(listOfNotNull(p.position, headline).joinToString(" · ")) },
                        modifier = Modifier.clickable(role = Role.Button) { onOpenPlayer(p.id) },
                    )
                }
                if (page.news.isNotEmpty()) {
                    item { SectionHeader("Related news") }
                    items(page.news, key = { "n-" + it.id }) { NewsRow(it) }
                }
            }
        }
    }
}

// ---------------------------------------------------------------- player

@Composable
fun PlayerScreen(id: String, onBack: () -> Unit, onOpenMatch: (String) -> Unit, onOpenTeam: (String) -> Unit) {
    val graph = rememberGraph()
    val vm: PageViewModel<com.statsmatchfocus.core.PlayerPage> =
        viewModel(key = "player-$id", factory = PageViewModel.factory { graph.sports.player(id) })
    val loaded by vm.state.collectAsStateWithLifecycle()
    val followed = rememberFollowState(graph)
    val scope = rememberCoroutineScope()
    val page = loaded?.data
    PageScaffold(page?.player?.name ?: "Player", onBack, actions = {
        page?.let { p ->
            FollowToggle((FollowKind.PLAYER to id) in followed, p.player.name) {
                scope.launch { graph.follows.toggle(Follow(FollowKind.PLAYER, id, p.player.name, p.player.sport)) }
            }
        }
    }) {
        when {
            loaded == null -> Loading()
            page == null -> ErrorState(loaded?.error ?: "Unavailable") { vm.refresh() }
            else -> LazyColumn(Modifier.fillMaxSize()) {
                val p = page.player
                item {
                    Column(Modifier.padding(16.dp)) {
                        Text(p.name, style = MaterialTheme.typography.headlineSmall)
                        Text(listOfNotNull(p.position, p.nationality, p.birthYear?.let { "Born $it" }).joinToString(" · "),
                            style = MaterialTheme.typography.bodyMedium)
                        page.teamName?.let { team ->
                            Text(team, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(top = 4.dp).clickable(enabled = p.teamId != null, role = Role.Button) {
                                    p.teamId?.let(onOpenTeam)
                                })
                        }
                    }
                }
                item { SectionHeader("Season statistics") }
                if (p.seasonStats.isEmpty()) item { Text("Season statistics are unavailable.", Modifier.padding(16.dp)) }
                items(p.seasonStats.entries.toList(), key = { "s-" + it.key }) { (k, v) ->
                    ListItem(headlineContent = { Text(StatText.statLabel(k)) }, trailingContent = { ValueText(StatText.value(v)) })
                }
                item { SectionHeader("Recent performances") }
                if (page.performances.isEmpty()) {
                    item { Text("Match-by-match figures are unavailable for this player.", Modifier.padding(16.dp)) }
                }
                items(page.performances, key = { "perf-" + it.matchId }) { perf ->
                    ListItem(
                        headlineContent = { Text("v ${perf.opponent}") },
                        supportingContent = {
                            Text(perf.summary + perf.stats.filterValues { it == null }.keys
                                .joinToString("") { " · ${StatText.statLabel(it)}: Unavailable" })
                        },
                        overlineContent = { Text(TimeText.localTime(perf.date, ZoneId.systemDefault()) + " · " +
                            TimeText.dayLabel(TimeText.localDate(perf.date, ZoneId.systemDefault()), LocalDate.now())) },
                        modifier = Modifier.clickable(role = Role.Button) { onOpenMatch(perf.matchId) },
                    )
                }
            }
        }
    }
}

@Composable
fun NewsRow(item: NewsItem) {
    val context = LocalContext.current
    val zone = remember { ZoneId.systemDefault() }
    val published = TimeText.ago(item.publishedAt, Instant.now())
    val summary = item.summary
    ListItem(
        overlineContent = { Text("${item.kind.replaceFirstChar { it.uppercase() }} · ${item.sourceName} · $published") },
        headlineContent = { Text(item.title) },
        supportingContent = if (summary != null) {
            { Text(summary, maxLines = 2, overflow = TextOverflow.Ellipsis) }
        } else null,
        modifier = Modifier.fillMaxWidth()
            .clickable(role = Role.Button, onClickLabel = "Open article at ${item.sourceName}") {
                runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(item.url))) }
            }
            .semantics(mergeDescendants = true) {
                contentDescription = "${item.title}. ${item.sourceName}, published ${TimeText.localTime(item.publishedAt, zone)}" +
                    if (item.isDemo) ". Demo article" else ""
            },
    )
}
