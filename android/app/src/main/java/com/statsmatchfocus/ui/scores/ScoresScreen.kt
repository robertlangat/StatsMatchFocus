package com.statsmatchfocus.ui.scores

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.R
import com.statsmatchfocus.core.CompetitionGroup
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.FollowRules
import com.statsmatchfocus.core.FreshnessRules
import com.statsmatchfocus.core.MatchSummary
import com.statsmatchfocus.core.ScoresPage
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.core.TimeText
import com.statsmatchfocus.ui.components.DemoBanner
import com.statsmatchfocus.ui.components.EmptyState
import com.statsmatchfocus.ui.components.ErrorState
import com.statsmatchfocus.ui.components.FollowToggle
import com.statsmatchfocus.ui.components.FreshnessBar
import com.statsmatchfocus.ui.components.LiveRefreshEffect
import com.statsmatchfocus.ui.components.Loading
import com.statsmatchfocus.ui.components.MatchRow
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.rememberGraph
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset

data class ScoresUiState(
    val zone: ZoneId,
    val today: LocalDate,
    val date: LocalDate,
    val liveOnly: Boolean = false,
    val loading: Boolean = true,
    val refreshing: Boolean = false,
    val page: ScoresPage? = null,
    val savedAt: Instant? = null,
    val error: String? = null,
    val follows: List<Follow> = emptyList(),
    val preferredSports: Set<Sport> = emptySet(),
) {
    val groups: List<CompetitionGroup>
        get() {
            val all = page?.groups ?: return emptyList()
            val ordered = FollowRules.filterSports(FollowRules.order(all, follows), preferredSports)
            return if (liveOnly) FollowRules.liveOnly(ordered) else ordered
        }
    val yourMatches: List<MatchSummary>
        get() = page?.let { p ->
            FollowRules.yourMatches(p.groups, follows).filter { !liveOnly || it.status.isActive }
        } ?: emptyList()
    val liveCount: Int get() = page?.groups?.sumOf { g -> g.matches.count { it.status.isActive } } ?: 0
}

class ScoresViewModel(private val graph: AppGraph, zone: ZoneId = ZoneId.systemDefault()) : ViewModel() {
    private val today = LocalDate.now(zone)
    private val _state = MutableStateFlow(ScoresUiState(zone, today, today))
    val state: StateFlow<ScoresUiState> = _state.asStateFlow()
    private var job: Job? = null

    init {
        viewModelScope.launch { graph.follows.follows.collect { f -> _state.update { it.copy(follows = f) } } }
        viewModelScope.launch {
            graph.settings.settings.collect { s -> _state.update { it.copy(preferredSports = s.preferredSports) } }
        }
        load(showSpinner = true)
    }

    fun selectDate(date: LocalDate) {
        if (date == _state.value.date) return
        _state.update { it.copy(date = date, page = null, error = null) }
        load(showSpinner = true)
    }

    fun setLiveOnly(live: Boolean) = _state.update { it.copy(liveOnly = live) }

    fun refresh() = load(showSpinner = false, pull = true)

    fun silentRefresh() = load(showSpinner = false)

    fun toggleFollowCompetition(group: CompetitionGroup) = viewModelScope.launch {
        graph.follows.toggle(Follow(FollowKind.COMPETITION, group.competitionId, group.name, group.sport))
    }

    private fun load(showSpinner: Boolean, pull: Boolean = false) {
        job?.cancel()
        val s = _state.value
        job = viewModelScope.launch {
            if (showSpinner) {
                graph.sports.cached(graph.sports.scoresKey(s.date, s.zone), com.statsmatchfocus.core.ApiParser::scores)?.let { c ->
                    _state.update { it.copy(page = c.data, savedAt = c.savedAt, loading = false) }
                }
            }
            _state.update { it.copy(loading = showSpinner && it.page == null, refreshing = pull) }
            val follows = graph.follows.all()
            val result = graph.sports.scores(s.date, s.zone, FollowRules.teamIds(follows), FollowRules.competitionIds(follows))
            _state.update {
                it.copy(page = result.data ?: it.page, savedAt = result.savedAt ?: it.savedAt, error = result.error,
                    loading = false, refreshing = false)
            }
        }
    }

    companion object {
        fun factory(graph: AppGraph) = viewModelFactory { initializer { ScoresViewModel(graph) } }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScoresScreen(onOpenMatch: (String) -> Unit, onOpenCompetition: (String) -> Unit) {
    val graph = rememberGraph()
    val vm: ScoresViewModel = viewModel(factory = ScoresViewModel.factory(graph))
    val state by vm.state.collectAsStateWithLifecycle()
    var showPicker by remember { mutableStateOf(false) }

    // Poll while live matches are on screen; the backend serves these from a
    // shared cache, so many fans refreshing never multiplies provider calls.
    LiveRefreshEffect(enabled = state.liveCount > 0 && state.date == state.today, intervalMillis = 30_000) {
        vm.silentRefresh()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Scores") },
                actions = {
                    IconButton(onClick = { showPicker = true }) {
                        Icon(painterResource(R.drawable.ic_calendar), contentDescription = "Pick a date")
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            DateRail(state.today, state.date, vm::selectDate)
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                FilterChip(
                    selected = state.liveOnly,
                    onClick = { vm.setLiveOnly(!state.liveOnly) },
                    label = { Text(if (state.liveCount > 0) "Live now (${state.liveCount})" else "Live now") },
                    modifier = Modifier.semantics {
                        contentDescription = "Show only live matches, ${state.liveCount} live"
                    },
                )
                Spacer(Modifier.weight(1f))
                Text(TimeText.dayLabel(state.date, state.today), style = MaterialTheme.typography.labelLarge)
            }
            val page = state.page
            when {
                state.loading && page == null -> Loading()
                page == null && state.error != null ->
                    ErrorState("${state.error}. If the backend runs on your computer, set its address in Settings → Server.") { vm.refresh() }
                else -> PullToRefreshBox(isRefreshing = state.refreshing, onRefresh = vm::refresh, modifier = Modifier.fillMaxSize()) {
                    ScoresList(state, onOpenMatch, onOpenCompetition, vm::toggleFollowCompetition) { vm.setLiveOnly(false) }
                }
            }
        }
    }

    if (showPicker) {
        val pickerState = rememberDatePickerState(
            initialSelectedDateMillis = state.date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
        )
        DatePickerDialog(
            onDismissRequest = { showPicker = false },
            confirmButton = {
                TextButton(onClick = {
                    pickerState.selectedDateMillis?.let {
                        vm.selectDate(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate())
                    }
                    showPicker = false
                }) { Text("Show") }
            },
            dismissButton = { TextButton(onClick = { showPicker = false }) { Text("Cancel") } },
        ) { DatePicker(state = pickerState) }
    }
}

@Composable
private fun DateRail(today: LocalDate, selected: LocalDate, onSelect: (LocalDate) -> Unit) {
    val days = remember(today, selected) {
        (TimeText.dateRail(today, 6) + selected).distinct().sorted()
    }
    val listState = rememberLazyListState(initialFirstVisibleItemIndex = 0)
    LazyRow(
        state = listState,
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        items(days, key = { it.toString() }) { day ->
            val label = TimeText.dayLabel(day, today)
            FilterChip(
                selected = day == selected,
                onClick = { onSelect(day) },
                label = { Text(label) },
                modifier = Modifier.semantics { contentDescription = "Matches for $label" },
            )
        }
    }
}

@Composable
private fun ScoresList(
    state: ScoresUiState,
    onOpenMatch: (String) -> Unit,
    onOpenCompetition: (String) -> Unit,
    onToggleFollow: (CompetitionGroup) -> Unit,
    onShowAll: () -> Unit,
) {
    val page = state.page ?: return
    val freshness = FreshnessRules.describe(page.freshness, state.savedAt, state.error, state.liveCount > 0,
        Instant.now(), state.zone)
    val groups = state.groups
    val mine = state.yourMatches
    val followedComps = FollowRules.competitionIds(state.follows)
    LazyColumn(Modifier.fillMaxSize()) {
        if (page.demo) item { DemoBanner() }
        item { FreshnessBar(freshness) }
        if (mine.isNotEmpty()) {
            item { SectionHeader("Your teams and matches") }
            items(mine, key = { "mine-" + it.id }) { m ->
                MatchRow(m, state.zone, state.today, { onOpenMatch(m.id) }, highlighted = true)
            }
            item { HorizontalDivider(Modifier.padding(top = 8.dp)) }
        }
        if (groups.isEmpty()) {
            item {
                if (state.liveOnly) EmptyState("Nothing live right now", "Live matches appear here as soon as they start.",
                    "Show all matches", onShowAll)
                else EmptyState("No matches on this day", "Pick another date, or follow competitions in Explore.")
            }
        }
        groups.forEach { group ->
            item(key = "h-" + group.competitionId) {
                Row(
                    Modifier.fillMaxWidth()
                        .clickable(role = Role.Button, onClickLabel = "Open competition") { onOpenCompetition(group.competitionId) }
                        .padding(start = 16.dp, end = 4.dp, top = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f).semantics(mergeDescendants = true) { heading() }) {
                        Text(group.name, style = MaterialTheme.typography.titleSmall)
                        Text(group.sport.label, style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    FollowToggle(group.competitionId in followedComps, group.name) { onToggleFollow(group) }
                    Spacer(Modifier.width(4.dp))
                }
            }
            items(group.matches, key = { group.competitionId + "-" + it.id }) { m ->
                MatchRow(m, state.zone, state.today, { onOpenMatch(m.id) })
            }
        }
    }
}
