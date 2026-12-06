package com.statsmatchfocus.ui.match

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.core.AlertKinds
import com.statsmatchfocus.core.ApiParser
import com.statsmatchfocus.core.CommentaryPage
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.MatchDetail
import com.statsmatchfocus.core.Side
import com.statsmatchfocus.core.TeamRef
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.Instant

data class MatchUiState(
    val loading: Boolean = true,
    val detail: MatchDetail? = null,
    val savedAt: Instant? = null,
    val error: String? = null,
    val commentary: CommentaryPage? = null,
    val commentaryError: String? = null,
    val followingMatch: Boolean = false,
    val muted: Boolean = false,
    val followedTeams: Set<String> = emptySet(),
    val alertsEnabled: Boolean = false,
)

class MatchViewModel(private val graph: AppGraph, val matchId: String, val reader: CommentaryReader) : ViewModel() {
    private val _state = MutableStateFlow(MatchUiState())
    val state: StateFlow<MatchUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            graph.follows.follows.collect { follows ->
                val matchFollow = follows.firstOrNull { it.kind == FollowKind.MATCH && it.id == matchId }
                _state.update {
                    it.copy(
                        followingMatch = matchFollow != null && matchFollow.alerts.isNotEmpty(),
                        muted = matchFollow?.muted == true,
                        followedTeams = follows.filter { f -> f.kind == FollowKind.TEAM }.map { f -> f.id }.toSet(),
                    )
                }
            }
        }
        viewModelScope.launch { graph.settings.settings.collect { s -> _state.update { it.copy(alertsEnabled = s.alertsEnabled) } } }
        viewModelScope.launch {
            graph.sports.cached("match:$matchId", ApiParser::matchDetail)?.let { c ->
                _state.update { it.copy(detail = c.data, savedAt = c.savedAt, loading = false) }
            }
            refresh()
        }
    }

    fun refresh() = viewModelScope.launch {
        val result = graph.sports.match(matchId)
        _state.update {
            it.copy(detail = result.data ?: it.detail, savedAt = result.savedAt ?: it.savedAt, error = result.error, loading = false)
        }
        if (_state.value.commentary != null) loadCommentary()
    }

    fun loadCommentary() = viewModelScope.launch {
        val result = graph.sports.commentary(matchId)
        _state.update { it.copy(commentary = result.data ?: it.commentary, commentaryError = result.error) }
    }

    fun toggleFollowMatch() = viewModelScope.launch {
        val d = _state.value.detail ?: return@launch
        val name = "${d.summary.home.name} v ${d.summary.away.name}"
        if (_state.value.followingMatch) graph.follows.unfollow(FollowKind.MATCH, matchId)
        else graph.follows.follow(Follow(FollowKind.MATCH, matchId, name, d.summary.sport, AlertKinds.DEFAULT))
    }

    /** Muting keeps the match (and its teams) followed but silences its alerts. */
    fun setMuted(muted: Boolean) = viewModelScope.launch {
        val d = _state.value.detail ?: return@launch
        val existing = graph.follows.all().firstOrNull { it.kind == FollowKind.MATCH && it.id == matchId }
        when {
            existing != null && !muted && existing.alerts.isEmpty() -> graph.follows.unfollow(FollowKind.MATCH, matchId)
            existing != null -> graph.follows.setMuted(FollowKind.MATCH, matchId, muted)
            muted -> graph.follows.follow(Follow(FollowKind.MATCH, matchId,
                "${d.summary.home.name} v ${d.summary.away.name}", d.summary.sport, emptySet(), muted = true))
        }
    }

    fun toggleFollowTeam(team: TeamRef) = viewModelScope.launch {
        val sport = _state.value.detail?.summary?.sport
        graph.follows.toggle(Follow(FollowKind.TEAM, team.id, team.name, sport))
    }

    fun readAloud() {
        val entries = _state.value.commentary?.entries ?: return
        // Oldest first reads naturally; keep it short.
        reader.read(entries.take(12).reversed().map { e ->
            listOfNotNull(e.clock, e.text, if (e.retracted) "This was later cancelled." else null).joinToString(". ")
        })
    }

    fun stopReading() = reader.stop()

    override fun onCleared() {
        reader.shutdown()
    }

    fun teamName(side: Side): String = _state.value.detail?.summary?.let { if (side == Side.HOME) it.home.name else it.away.name } ?: ""

    companion object {
        fun factory(graph: AppGraph, matchId: String, reader: () -> CommentaryReader) = viewModelFactory {
            initializer { MatchViewModel(graph, matchId, reader()) }
        }
    }
}
