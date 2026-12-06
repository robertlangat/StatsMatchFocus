package com.statsmatchfocus.ui.explore

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.R
import com.statsmatchfocus.core.Competition
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.Meta
import com.statsmatchfocus.core.SearchResults
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.ui.components.FollowToggle
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.TeamBadge
import com.statsmatchfocus.ui.components.rememberGraph
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ExploreUiState(
    val query: String = "",
    val results: SearchResults? = null,
    val searchError: String? = null,
    val competitions: List<Competition> = emptyList(),
    val meta: Meta? = null,
    val follows: List<Follow> = emptyList(),
)

@OptIn(FlowPreview::class)
class ExploreViewModel(private val graph: AppGraph) : ViewModel() {
    private val _state = MutableStateFlow(ExploreUiState())
    val state: StateFlow<ExploreUiState> = _state.asStateFlow()
    private val queries = MutableStateFlow("")

    init {
        viewModelScope.launch {
            val comps = graph.sports.competitions()
            val meta = graph.sports.meta()
            _state.update { it.copy(competitions = comps.data ?: emptyList(), meta = meta.data) }
        }
        viewModelScope.launch { graph.follows.follows.collect { f -> _state.update { it.copy(follows = f) } } }
        viewModelScope.launch {
            queries.debounce(350).distinctUntilChanged().collect { q ->
                if (q.trim().length < 2) {
                    _state.update { it.copy(results = null, searchError = null) }
                } else {
                    val r = graph.sports.search(q.trim())
                    _state.update { it.copy(results = r.data, searchError = r.error) }
                }
            }
        }
    }

    fun setQuery(q: String) {
        _state.update { it.copy(query = q) }
        queries.value = q
    }

    fun toggle(follow: Follow) = viewModelScope.launch { graph.follows.toggle(follow) }

    companion object {
        fun factory(graph: AppGraph) = viewModelFactory { initializer { ExploreViewModel(graph) } }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExploreScreen(onOpenCompetition: (String) -> Unit, onOpenTeam: (String) -> Unit, onOpenPlayer: (String) -> Unit) {
    val graph = rememberGraph()
    val vm: ExploreViewModel = viewModel(factory = ExploreViewModel.factory(graph))
    val state by vm.state.collectAsStateWithLifecycle()
    val followed = state.follows.map { it.kind to it.id }.toSet()

    Scaffold(topBar = { TopAppBar(title = { Text("Explore") }) }) { padding ->
        LazyColumn(Modifier.padding(padding).fillMaxSize()) {
            item {
                OutlinedTextField(
                    value = state.query,
                    onValueChange = vm::setQuery,
                    label = { Text("Search competitions, teams and players") },
                    leadingIcon = { Icon(painterResource(R.drawable.ic_nav_explore), contentDescription = null) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().padding(16.dp),
                )
            }
            val results = state.results
            if (results != null) {
                if (results.competitions.isEmpty() && results.teams.isEmpty() && results.players.isEmpty()) {
                    item { Text("No results for “${state.query}”", Modifier.padding(16.dp)) }
                }
                if (results.competitions.isNotEmpty()) item { SectionHeader("Competitions") }
                items(results.competitions, key = { "c-" + it.id }) { c ->
                    CompetitionItem(c, (FollowKind.COMPETITION to c.id) in followed, onOpenCompetition) {
                        vm.toggle(Follow(FollowKind.COMPETITION, c.id, c.name, c.sport))
                    }
                }
                if (results.teams.isNotEmpty()) item { SectionHeader("Teams") }
                items(results.teams, key = { "t-" + it.id }) { t ->
                    ListItem(
                        headlineContent = { Text(t.name) },
                        supportingContent = { Text(t.sport.label) },
                        leadingContent = { TeamBadge(t.id, t.shortName, t.name, 36) },
                        trailingContent = {
                            FollowToggle((FollowKind.TEAM to t.id) in followed, t.name) {
                                vm.toggle(Follow(FollowKind.TEAM, t.id, t.name, t.sport))
                            }
                        },
                        modifier = Modifier.clickable(role = Role.Button) { onOpenTeam(t.id) },
                    )
                }
                if (results.players.isNotEmpty()) item { SectionHeader("Players") }
                items(results.players, key = { "p-" + it.id }) { p ->
                    ListItem(
                        headlineContent = { Text(p.name) },
                        supportingContent = { Text(listOfNotNull(p.position, p.sport.label).joinToString(" · ")) },
                        trailingContent = {
                            FollowToggle((FollowKind.PLAYER to p.id) in followed, p.name) {
                                vm.toggle(Follow(FollowKind.PLAYER, p.id, p.name, p.sport))
                            }
                        },
                        modifier = Modifier.clickable(role = Role.Button) { onOpenPlayer(p.id) },
                    )
                }
            } else {
                state.searchError?.let { item { Text(it, Modifier.padding(16.dp), color = MaterialTheme.colorScheme.error) } }
                Sport.entries.forEach { sport ->
                    val comps = state.competitions.filter { it.sport == sport }
                    val availability = state.meta?.sports?.firstOrNull { it.sport == sport }
                    item(key = "sport-" + sport.key) { SectionHeader(sport.label) }
                    if (availability != null) {
                        item(key = "cov-" + sport.key) { CoverageLine(availability.available, availability.features, availability.notes) }
                    }
                    items(comps, key = { "all-" + it.id }) { c ->
                        CompetitionItem(c, (FollowKind.COMPETITION to c.id) in followed, onOpenCompetition) {
                            vm.toggle(Follow(FollowKind.COMPETITION, c.id, c.name, c.sport))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CompetitionItem(c: Competition, following: Boolean, onOpen: (String) -> Unit, onToggle: () -> Unit) {
    ListItem(
        headlineContent = { Text(c.name) },
        supportingContent = { Text(listOfNotNull(c.country, c.season).joinToString(" · ")) },
        trailingContent = { FollowToggle(following, c.name, onToggle) },
        modifier = Modifier.clickable(role = Role.Button) { onOpen(c.id) },
    )
}

/** States plainly which features the connected data provider offers for a sport. */
@Composable
private fun CoverageLine(available: Boolean, features: Map<String, String>, notes: String?) {
    Column(Modifier.padding(horizontal = 16.dp)) {
        if (!available) {
            Text("Not available with the current data provider.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            val names = mapOf("live_scores" to "Live scores", "events" to "Events", "lineups" to "Lineups",
                "statistics" to "Stats", "standings" to "Tables", "leaders" to "Leaders", "commentary" to "Commentary",
                "highlights" to "Highlights")
            val on = names.filter { features[it.key] == "available" }.values
            val partial = names.filter { features[it.key] == "partial" }.values
            val off = names.filter { (features[it.key] ?: "unavailable") == "unavailable" }.values
            Text("Available: ${on.joinToString(", ").ifEmpty { "none" }}", style = MaterialTheme.typography.bodySmall)
            if (partial.isNotEmpty()) Text("Some matches: ${partial.joinToString(", ")}", style = MaterialTheme.typography.bodySmall)
            if (off.isNotEmpty()) Text("Unavailable: ${off.joinToString(", ")}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        notes?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
}
