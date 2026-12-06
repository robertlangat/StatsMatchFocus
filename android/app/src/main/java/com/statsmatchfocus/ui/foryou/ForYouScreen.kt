package com.statsmatchfocus.ui.foryou

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.selection.toggleable
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.R
import com.statsmatchfocus.core.AlertKinds
import com.statsmatchfocus.core.FeedPage
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.FollowRules
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.ui.components.DemoBanner
import com.statsmatchfocus.ui.components.FollowToggle
import com.statsmatchfocus.ui.components.Loading
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.rememberEnableAlerts
import com.statsmatchfocus.ui.components.rememberGraph
import com.statsmatchfocus.ui.pages.NewsRow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ForYouUiState(
    val follows: List<Follow> = emptyList(),
    val feed: FeedPage? = null,
    val feedError: String? = null,
    val loading: Boolean = true,
    val preferredSports: Set<Sport> = emptySet(),
    val alertsEnabled: Boolean = false,
)

class ForYouViewModel(private val graph: AppGraph) : ViewModel() {
    private val _state = MutableStateFlow(ForYouUiState())
    val state: StateFlow<ForYouUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            graph.follows.follows.distinctUntilChanged().collect { f ->
                _state.update { it.copy(follows = f) }
                loadFeed()
            }
        }
        viewModelScope.launch {
            graph.settings.settings.collect { s ->
                _state.update { it.copy(preferredSports = s.preferredSports, alertsEnabled = s.alertsEnabled) }
            }
        }
    }

    fun loadFeed() = viewModelScope.launch {
        val f = _state.value.follows
        val result = graph.sports.feed(FollowRules.teamIds(f), FollowRules.competitionIds(f), _state.value.preferredSports)
        _state.update { it.copy(feed = result.data ?: it.feed, feedError = result.error, loading = false) }
    }

    fun unfollow(f: Follow) = viewModelScope.launch { graph.follows.unfollow(f.kind, f.id) }
    fun follow(f: Follow) = viewModelScope.launch { graph.follows.toggle(f) }
    fun setAlerts(f: Follow, alerts: Set<String>) = viewModelScope.launch { graph.follows.setAlerts(f.kind, f.id, alerts) }
    fun setMuted(f: Follow, muted: Boolean) = viewModelScope.launch { graph.follows.setMuted(f.kind, f.id, muted) }
    fun toggleSport(sport: Sport) = viewModelScope.launch {
        val current = _state.value.preferredSports
        graph.settings.setPreferredSports(if (sport in current) current - sport else current + sport)
    }

    companion object {
        fun factory(graph: AppGraph) = viewModelFactory { initializer { ForYouViewModel(graph) } }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ForYouScreen(
    onOpenTeam: (String) -> Unit,
    onOpenCompetition: (String) -> Unit,
    onOpenMatch: (String) -> Unit,
    onOpenPlayer: (String) -> Unit,
    onOpenExplore: () -> Unit,
) {
    val graph = rememberGraph()
    val vm: ForYouViewModel = viewModel(factory = ForYouViewModel.factory(graph))
    val state by vm.state.collectAsStateWithLifecycle()
    var editing by remember { mutableStateOf<Follow?>(null) }
    val enableAlerts = rememberEnableAlerts(graph)

    Scaffold(topBar = { TopAppBar(title = { Text("For You") }) }) { padding ->
        LazyColumn(Modifier.padding(padding).fillMaxSize()) {
            val feed = state.feed
            if (feed?.demo == true) item { DemoBanner() }
            if (state.follows.isEmpty()) {
                item {
                    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Make StatsMatchFocus yours", style = MaterialTheme.typography.titleLarge)
                        Text("Follow teams, players and competitions to put their matches first on Scores, get alerts, and see their news here. No account needed.",
                            style = MaterialTheme.typography.bodyMedium)
                        Text("Sports you care about", style = MaterialTheme.typography.labelLarge)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Sport.entries.forEach { s ->
                                FilterChip(selected = s in state.preferredSports, onClick = { vm.toggleSport(s) }, label = { Text(s.label) })
                            }
                        }
                        Button(onClick = onOpenExplore) { Text("Find teams and players") }
                    }
                }
                val suggestions = feed?.suggestedCompetitions.orEmpty()
                    .filter { state.preferredSports.isEmpty() || it.sport in state.preferredSports }
                if (suggestions.isNotEmpty()) {
                    item { SectionHeader("Popular competitions to follow") }
                    items(suggestions, key = { "sug-" + it.id }) { c ->
                        ListItem(
                            headlineContent = { Text(c.name) },
                            supportingContent = { Text(c.sport.label) },
                            trailingContent = {
                                FollowToggle(false, c.name) { vm.follow(Follow(FollowKind.COMPETITION, c.id, c.name, c.sport)) }
                            },
                            modifier = Modifier.clickable(role = Role.Button) { onOpenCompetition(c.id) },
                        )
                    }
                }
            } else {
                item {
                    SectionHeader("Following") {
                        if (!state.alertsEnabled) TextButton(onClick = enableAlerts) { Text("Turn on alerts") }
                    }
                }
                items(state.follows, key = { "f-" + it.kind.key + it.id }) { f ->
                    ListItem(
                        headlineContent = { Text(f.name) },
                        supportingContent = {
                            val kind = f.kind.key.replaceFirstChar { it.uppercase() }
                            val alerts = when {
                                f.muted -> "Alerts muted"
                                f.alerts.isEmpty() -> "No alerts"
                                else -> "${f.alerts.size} alert types"
                            }
                            Text(listOfNotNull(kind, f.sport?.label, alerts).joinToString(" · "))
                        },
                        trailingContent = {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                IconButton(onClick = { editing = f }) {
                                    Icon(painterResource(if (f.muted) R.drawable.ic_bell_off else R.drawable.ic_bell),
                                        contentDescription = "Alert settings for ${f.name}")
                                }
                                FollowToggle(true, f.name) { vm.unfollow(f) }
                            }
                        },
                        modifier = Modifier.clickable(role = Role.Button) {
                            when (f.kind) {
                                FollowKind.TEAM -> onOpenTeam(f.id)
                                FollowKind.COMPETITION -> onOpenCompetition(f.id)
                                FollowKind.MATCH -> onOpenMatch(f.id)
                                FollowKind.PLAYER -> onOpenPlayer(f.id)
                            }
                        },
                    )
                }
            }
            item { SectionHeader(if (feed?.personalized == true) "Headlines for you" else "Top stories") }
            when {
                feed == null && state.loading -> item { Loading() }
                feed == null -> item { Text(state.feedError ?: "News is unavailable right now.", Modifier.padding(16.dp)) }
                feed.items.isEmpty() -> item {
                    Text("No articles from permitted sources yet.", Modifier.padding(16.dp),
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                else -> items(feed.items, key = { "news-" + it.id }) { NewsRow(it) }
            }
        }
    }

    editing?.let { f -> AlertChoicesDialog(f, onDismiss = { editing = null }, onSave = { alerts, muted ->
        vm.setAlerts(f, alerts)
        if (f.kind == FollowKind.MATCH) vm.setMuted(f, muted)
        if (alerts.isNotEmpty() && !state.alertsEnabled) enableAlerts()
        editing = null
    }) }
}

@Composable
private fun AlertChoicesDialog(follow: Follow, onDismiss: () -> Unit, onSave: (Set<String>, Boolean) -> Unit) {
    var chosen by remember(follow) { mutableStateOf(follow.alerts) }
    var muted by remember(follow) { mutableStateOf(follow.muted) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Alerts for ${follow.name}") },
        text = {
            Column {
                AlertKinds.forSport(follow.sport).forEach { kind ->
                    Row(
                        Modifier.fillMaxWidth()
                            .toggleable(value = kind in chosen, role = Role.Checkbox) { on -> chosen = if (on) chosen + kind else chosen - kind }
                            .padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = kind in chosen, onCheckedChange = null)
                        Text(AlertKinds.label(kind), Modifier.padding(start = 8.dp))
                    }
                }
                if (follow.kind == FollowKind.MATCH) {
                    Row(
                        Modifier.fillMaxWidth().toggleable(value = muted, role = Role.Checkbox) { muted = it }.padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = muted, onCheckedChange = null)
                        Text("Mute this match", Modifier.padding(start = 8.dp))
                    }
                }
                Text("Corrections, such as a goal ruled out by VAR, are always sent for alerts you received.",
                    style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 8.dp))
            }
        },
        confirmButton = { TextButton(onClick = { onSave(chosen, muted) }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
