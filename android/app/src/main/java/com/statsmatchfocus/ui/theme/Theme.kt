package com.statsmatchfocus.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.statsmatchfocus.core.StatusTone
import com.statsmatchfocus.data.ThemeMode

/*
 * "Ink & Signal": deep ink surfaces with a single high-visibility signal
 * colour reserved for live action, so the eye goes straight to what is
 * happening now. Every coloured state also carries text.
 */
val Ink = Color(0xFF10202B)
val Signal = Color(0xFFD4F25A)
private val Teal = Color(0xFF1E4D5C)
private val Paper = Color(0xFFF4F6F2)
private val Amber = Color(0xFFF2B84B)

private val LightColors = lightColorScheme(
    primary = Teal, onPrimary = Color.White,
    primaryContainer = Signal, onPrimaryContainer = Ink,
    secondary = Color(0xFF4F6169), onSecondary = Color.White,
    secondaryContainer = Color(0xFFDCE6E3), onSecondaryContainer = Ink,
    background = Paper, onBackground = Ink,
    surface = Color.White, onSurface = Ink,
    surfaceVariant = Color(0xFFE5EBE4), onSurfaceVariant = Color(0xFF3F4D54),
    outline = Color(0xFF77868C),
    error = Color(0xFFB3261E), errorContainer = Color(0xFFF9DEDC), onErrorContainer = Color(0xFF410E0B),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF9ED8E6), onPrimary = Ink,
    primaryContainer = Signal, onPrimaryContainer = Ink,
    secondary = Color(0xFFB4C7CE), onSecondary = Ink,
    secondaryContainer = Color(0xFF243641), onSecondaryContainer = Color(0xFFDCE6E3),
    background = Color(0xFF0B151C), onBackground = Color(0xFFE3EAEC),
    surface = Color(0xFF12202A), onSurface = Color(0xFFE3EAEC),
    surfaceVariant = Color(0xFF1C2C36), onSurfaceVariant = Color(0xFFB9C7CC),
    outline = Color(0xFF7D8E95),
    error = Color(0xFFF2B8B5), errorContainer = Color(0xFF601410), onErrorContainer = Color(0xFFF9DEDC),
)

@Immutable
data class ToneColors(val container: Color, val content: Color)

@Immutable
data class StatusPalette(
    val live: ToneColors,
    val breakTone: ToneColors,
    val upcoming: ToneColors,
    val finished: ToneColors,
    val problem: ToneColors,
) {
    fun of(tone: StatusTone): ToneColors = when (tone) {
        StatusTone.LIVE -> live
        StatusTone.BREAK -> breakTone
        StatusTone.UPCOMING -> upcoming
        StatusTone.FINISHED -> finished
        StatusTone.PROBLEM -> problem
    }
}

val LocalStatusPalette = staticCompositionLocalOf {
    StatusPalette(
        ToneColors(Signal, Ink), ToneColors(Amber, Ink), ToneColors(Color.Transparent, Ink),
        ToneColors(Color(0xFFE5EBE4), Ink), ToneColors(Color(0xFFF9DEDC), Color(0xFF410E0B)),
    )
}

/** Tabular figures so scores and clocks do not jump as digits change. */
private val Tabular = "tnum"

private val SmfTypography = Typography().let { t ->
    t.copy(
        headlineMedium = t.headlineMedium.copy(fontWeight = FontWeight.Bold, fontFeatureSettings = Tabular),
        headlineSmall = t.headlineSmall.copy(fontWeight = FontWeight.SemiBold),
        titleMedium = t.titleMedium.copy(fontWeight = FontWeight.SemiBold),
        labelLarge = t.labelLarge.copy(fontFeatureSettings = Tabular),
        bodyLarge = t.bodyLarge.copy(fontFeatureSettings = Tabular),
    )
}

val ScoreStyle = TextStyle(fontSize = 20.sp, fontWeight = FontWeight.Bold, fontFeatureSettings = Tabular)
val BigScoreStyle = TextStyle(fontSize = 40.sp, fontWeight = FontWeight.Black, fontFeatureSettings = Tabular)

@Composable
fun StatsMatchFocusTheme(mode: ThemeMode, content: @Composable () -> Unit) {
    val dark = when (mode) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.LIGHT -> false
        ThemeMode.DARK -> true
    }
    val colors = if (dark) DarkColors else LightColors
    val palette = StatusPalette(
        live = ToneColors(Signal, Ink),
        breakTone = ToneColors(Amber, Ink),
        upcoming = ToneColors(Color.Transparent, colors.onSurface),
        finished = ToneColors(colors.surfaceVariant, colors.onSurfaceVariant),
        problem = ToneColors(colors.errorContainer, colors.onErrorContainer),
    )
    androidx.compose.runtime.CompositionLocalProvider(LocalStatusPalette provides palette) {
        MaterialTheme(colorScheme = colors, typography = SmfTypography, content = content)
    }
}
