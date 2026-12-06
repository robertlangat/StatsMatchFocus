package com.statsmatchfocus.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.statsmatchfocus.core.Sport
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.util.UUID

enum class ThemeMode { SYSTEM, LIGHT, DARK }

data class UserSettings(
    val theme: ThemeMode = ThemeMode.SYSTEM,
    /** Empty means "all sports". */
    val preferredSports: Set<Sport> = emptySet(),
    val alertsEnabled: Boolean = false,
    val notificationPermissionAsked: Boolean = false,
    val fcmToken: String? = null,
    val installId: String = "",
    val seenAlertKeys: List<String> = emptyList(),
    /** Backend address chosen in Settings; null means the build default. */
    val apiBaseUrl: String? = null,
)

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "settings")

class SettingsStore(private val context: Context) {
    private object Keys {
        val theme = stringPreferencesKey("theme")
        val sports = stringPreferencesKey("preferred_sports")
        val alerts = booleanPreferencesKey("alerts_enabled")
        val permissionAsked = booleanPreferencesKey("notification_permission_asked")
        val token = stringPreferencesKey("fcm_token")
        val installId = stringPreferencesKey("install_id")
        val seenAlerts = stringPreferencesKey("seen_alert_keys")
        val apiBase = stringPreferencesKey("api_base_url")
    }

    val settings: Flow<UserSettings> = context.dataStore.data.map { p ->
        UserSettings(
            theme = p[Keys.theme]?.let { runCatching { ThemeMode.valueOf(it) }.getOrNull() } ?: ThemeMode.SYSTEM,
            preferredSports = p[Keys.sports].orEmpty().split(',').mapNotNull { Sport.fromKey(it) }.toSet(),
            alertsEnabled = p[Keys.alerts] ?: false,
            notificationPermissionAsked = p[Keys.permissionAsked] ?: false,
            fcmToken = p[Keys.token],
            installId = p[Keys.installId].orEmpty(),
            seenAlertKeys = p[Keys.seenAlerts].orEmpty().split('\n').filter { it.isNotBlank() },
            apiBaseUrl = p[Keys.apiBase]?.takeIf { it.isNotBlank() },
        )
    }

    suspend fun current(): UserSettings = settings.first()

    /** Random, anonymous id for this install; used only to address push alerts. */
    suspend fun ensureInstallId(): String {
        val existing = current().installId
        if (existing.isNotEmpty()) return existing
        val id = UUID.randomUUID().toString()
        context.dataStore.edit { it[Keys.installId] = id }
        return id
    }

    suspend fun setTheme(mode: ThemeMode) = context.dataStore.edit { it[Keys.theme] = mode.name }

    suspend fun setPreferredSports(sports: Set<Sport>) =
        context.dataStore.edit { it[Keys.sports] = sports.joinToString(",") { s -> s.key } }

    suspend fun setAlertsEnabled(enabled: Boolean) = context.dataStore.edit { it[Keys.alerts] = enabled }

    suspend fun markPermissionAsked() = context.dataStore.edit { it[Keys.permissionAsked] = true }

    suspend fun setFcmToken(token: String) = context.dataStore.edit { it[Keys.token] = token }

    suspend fun setApiBaseUrl(url: String?) = context.dataStore.edit {
        if (url.isNullOrBlank()) it.remove(Keys.apiBase) else it[Keys.apiBase] = url
    }

    suspend fun setSeenAlertKeys(keys: List<String>) =
        context.dataStore.edit { it[Keys.seenAlerts] = keys.takeLast(300).joinToString("\n") }
}
