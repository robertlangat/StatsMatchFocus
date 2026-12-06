package com.statsmatchfocus.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.statsmatchfocus.AppGraph
import com.statsmatchfocus.R
import com.statsmatchfocus.SmfApplication
import com.statsmatchfocus.core.FreshnessUi
import com.statsmatchfocus.core.MatchSummary
import com.statsmatchfocus.core.StatusLabel
import com.statsmatchfocus.core.StatusLabels
import com.statsmatchfocus.core.StatusTone
import com.statsmatchfocus.core.TimeText
import com.statsmatchfocus.core.UNAVAILABLE
import com.statsmatchfocus.ui.theme.Ink
import com.statsmatchfocus.ui.theme.LocalStatusPalette
import com.statsmatchfocus.ui.theme.ScoreStyle
import kotlinx.coroutines.delay
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.absoluteValue

@Composable
fun rememberGraph(): AppGraph = (LocalContext.current.applicationContext as SmfApplication).graph

@Composable
fun StatusChip(label: StatusLabel, modifier: Modifier = Modifier) {
    val tone = LocalStatusPalette.current.of(label.tone)
    val border = if (label.tone == StatusTone.UPCOMING) BorderStroke(1.dp, MaterialTheme.colorScheme.outline) else null
    Surface(
        color = tone.container, contentColor = tone.content, shape = RoundedCornerShape(6.dp), border = border,
        modifier = modifier.semantics { contentDescription = label.spoken },
    ) {
        Row(Modifier.padding(horizontal = 8.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            if (label.tone == StatusTone.LIVE) {
                Box(Modifier.size(6.dp).clip(CircleShape).background(Ink))
                Spacer(Modifier.width(4.dp))
            }
            Text(label.chip, style = MaterialTheme.typography.labelLarge, maxLines = 1)
        }
    }
}

private val badgeColors = listOf(
    Color(0xFF1E4D5C), Color(0xFF5C3B1E), Color(0xFF3B1E5C), Color(0xFF1E5C2E),
    Color(0xFF5C1E3A), Color(0xFF2E3D6B), Color(0xFF6B4E2E), Color(0xFF2E6B66),
)

/** Original placeholder crest: initials on a colour derived from the team id. No third-party logos. */
@Composable
fun TeamBadge(id: String, short: String?, name: String, size: Int = 28) {
    val initials = (short ?: name.split(' ').mapNotNull { it.firstOrNull() }.joinToString("")).take(3).uppercase()
    Box(
        Modifier.size(size.dp).clip(CircleShape).background(badgeColors[id.hashCode().absoluteValue % badgeColors.size]),
        contentAlignment = Alignment.Center,
    ) {
        Text(initials, color = Color.White, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.Bold, maxLines = 1)
    }
}

@Composable
fun MatchRow(
    match: MatchSummary,
    zone: ZoneId,
    today: LocalDate,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    highlighted: Boolean = false,
) {
    val label = StatusLabels.of(match, zone)
    val spoken = StatusLabels.spokenSummary(match, zone)
    Row(
        modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 64.dp)
            .clickable(onClickLabel = "Open match details", role = Role.Button, onClick = onClick)
            .background(if (highlighted) MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.4f) else Color.Transparent)
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .semantics(mergeDescendants = true) { contentDescription = spoken },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.widthIn(min = 64.dp)) { StatusChip(label) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            TeamLine(match.home.id, match.home.short, match.home.name, match.homeScore, match.status.isActive)
            Spacer(Modifier.height(4.dp))
            TeamLine(match.away.id, match.away.short, match.away.name, match.awayScore, match.status.isActive)
            val situation = match.situation
            val original = match.originalStartTime
            val note = when {
                situation != null && match.status.isActive -> situation
                original != null -> "Moved from ${TimeText.kickoff(match.copy(startTime = original), zone, today)}"
                else -> match.statusDetail
            }
            if (note != null || match.isDemo) {
                Spacer(Modifier.height(4.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (match.isDemo) {
                        DemoTag()
                        Spacer(Modifier.width(6.dp))
                    }
                    if (note != null) {
                        Text(note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}

@Composable
private fun TeamLine(id: String, short: String?, name: String, score: Int?, live: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        TeamBadge(id, short, name, 22)
        Spacer(Modifier.width(8.dp))
        Text(name, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(score?.toString() ?: "", style = ScoreStyle,
            color = if (live) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun DemoTag() {
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = RoundedCornerShape(4.dp)) {
        Text("DEMO", Modifier.padding(horizontal = 6.dp, vertical = 2.dp), style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
fun DemoBanner() {
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, modifier = Modifier.fillMaxWidth()) {
        Text(
            "Demo mode – fictional teams and scripted events, not real results.",
            Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            style = MaterialTheme.typography.bodySmall,
        )
    }
}

@Composable
fun FreshnessBar(ui: FreshnessUi) {
    val warning = ui.warning
    val caption = ui.caption
    if (warning != null) {
        Surface(color = MaterialTheme.colorScheme.errorContainer, contentColor = MaterialTheme.colorScheme.onErrorContainer,
            modifier = Modifier.fillMaxWidth().semantics { stateDescription = "Out of date" }) {
            Text(warning, Modifier.padding(horizontal = 16.dp, vertical = 8.dp), style = MaterialTheme.typography.bodySmall)
        }
    } else if (caption != null) {
        Text(caption, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.End)
    }
}

@Composable
fun SectionHeader(title: String, modifier: Modifier = Modifier, trailing: (@Composable () -> Unit)? = null) {
    Row(
        modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 16.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium)
        trailing?.invoke()
    }
}

@Composable
fun FollowToggle(following: Boolean, name: String, onToggle: () -> Unit) {
    IconButton(onClick = onToggle, modifier = Modifier.semantics {
        stateDescription = if (following) "Following" else "Not following"
    }) {
        Icon(
            painterResource(if (following) R.drawable.ic_followed else R.drawable.ic_follow),
            contentDescription = if (following) "Unfollow $name" else "Follow $name",
            tint = if (following) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
fun Centered(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) { content() }
}

@Composable
fun Loading() = Centered { CircularProgressIndicator() }

@Composable
fun ErrorState(message: String, onRetry: () -> Unit) = Centered {
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(message, textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyLarge)
        Button(onClick = onRetry) { Text("Try again") }
    }
}

@Composable
fun EmptyState(title: String, body: String, actionLabel: String? = null, onAction: (() -> Unit)? = null) = Centered {
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Text(body, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (actionLabel != null && onAction != null) {
            OutlinedButton(onClick = onAction) { Text(actionLabel) }
        }
    }
}

/** Shows "Unavailable" for missing values so they are never mistaken for zero. */
@Composable
fun ValueText(value: String?, modifier: Modifier = Modifier) {
    if (value == null || value == UNAVAILABLE) {
        Text(UNAVAILABLE, modifier, style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    } else {
        Text(value, modifier, style = MaterialTheme.typography.bodyMedium)
    }
}

/** Runs [onTick] every [intervalMillis] while the screen is resumed and [enabled]. */
@Composable
fun LiveRefreshEffect(enabled: Boolean, intervalMillis: Long, onTick: () -> Unit) {
    val owner = LocalLifecycleOwner.current
    val tick by rememberUpdatedState(onTick)
    LaunchedEffect(enabled, owner) {
        if (!enabled) return@LaunchedEffect
        owner.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                delay(intervalMillis)
                tick()
            }
        }
    }
}
