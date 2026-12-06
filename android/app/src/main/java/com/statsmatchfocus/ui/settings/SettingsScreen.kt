package com.statsmatchfocus.ui.settings

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.OutlinedTextField
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.statsmatchfocus.BuildConfig
import com.statsmatchfocus.core.Meta
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.data.ThemeMode
import com.statsmatchfocus.data.UserSettings
import com.statsmatchfocus.ui.components.SectionHeader
import com.statsmatchfocus.ui.components.rememberEnableAlerts
import com.statsmatchfocus.ui.components.rememberGraph
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen() {
    val graph = rememberGraph()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val settings by graph.settings.settings.collectAsStateWithLifecycle(initialValue = UserSettings())
    var meta by remember { mutableStateOf<Meta?>(null) }
    var permissionDenied by remember { mutableStateOf(false) }
    val enableAlerts = rememberEnableAlerts(graph) { permissionDenied = true }
    LaunchedEffect(Unit) { meta = graph.sports.meta().data }

    Scaffold(topBar = { TopAppBar(title = { Text("Settings") }) }) { padding ->
        Column(Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState())) {
            SectionHeader("Appearance")
            Column(Modifier.selectableGroup()) {
                listOf(ThemeMode.SYSTEM to "Match system setting", ThemeMode.LIGHT to "Light", ThemeMode.DARK to "Dark").forEach { (mode, label) ->
                    Row(
                        Modifier.fillMaxWidth()
                            .selectable(selected = settings.theme == mode, role = Role.RadioButton) {
                                scope.launch { graph.settings.setTheme(mode) }
                            }
                            .padding(horizontal = 16.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(selected = settings.theme == mode, onClick = null)
                        Text(label, Modifier.padding(start = 12.dp), style = MaterialTheme.typography.bodyLarge)
                    }
                }
            }
            Text("Text size follows your phone's font size setting.", Modifier.padding(horizontal = 16.dp),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)

            SectionHeader("Preferred sports")
            Text("Scores and For You show only these sports. Leave all off to see everything.",
                Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall)
            FlowRow(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Sport.entries.forEach { s ->
                    FilterChip(
                        selected = s in settings.preferredSports,
                        onClick = {
                            scope.launch {
                                val cur = settings.preferredSports
                                graph.settings.setPreferredSports(if (s in cur) cur - s else cur + s)
                            }
                        },
                        label = { Text(s.label) },
                    )
                }
            }

            SectionHeader("Notifications")
            Row(
                Modifier.fillMaxWidth()
                    .toggleable(value = settings.alertsEnabled, role = Role.Switch) { on ->
                        if (on) enableAlerts() else scope.launch { graph.settings.setAlertsEnabled(false) }
                    }
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text("Match alerts", style = MaterialTheme.typography.bodyLarge)
                    Text("Kick-off, goals, touchdowns, red cards and final scores for what you follow. Choose alert types per team or match in For You.",
                        style = MaterialTheme.typography.bodySmall)
                }
                Switch(checked = settings.alertsEnabled, onCheckedChange = null)
            }
            if (!graph.pushAvailable) {
                Text("Push delivery is not configured in this build (no Firebase project). Alerts will start once the app is built with google-services.json.",
                    Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            if (permissionDenied) {
                Text("Notifications are blocked for StatsMatchFocus. You can allow them in system settings.",
                    Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            TextButton(onClick = {
                runCatching {
                    context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
                }
            }, modifier = Modifier.padding(horizontal = 8.dp)) { Text("Notification categories in system settings") }

            SectionHeader("Server")
            var serverText by remember(settings.apiBaseUrl) { mutableStateOf(settings.apiBaseUrl ?: graph.api.baseUrl) }
            var serverStatus by remember { mutableStateOf<String?>(null) }
            Text("Address of the StatsMatchFocus backend. On a phone, use your computer's Wi-Fi address, for example 192.168.1.20 (port 8000 is added for you).",
                Modifier.padding(horizontal = 16.dp), style = MaterialTheme.typography.bodySmall)
            OutlinedTextField(
                value = serverText,
                onValueChange = { serverText = it },
                label = { Text("Server address") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            )
            Row(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = {
                    scope.launch {
                        serverStatus = "Checking…"
                        serverStatus = if (!graph.setServer(serverText)) {
                            "That doesn't look like a valid address."
                        } else {
                            val result = graph.sports.meta()
                            result.data?.let { meta = it; "Connected to ${graph.api.baseUrl} (${it.mode} mode)." }
                                ?: "Saved ${graph.api.baseUrl}, but it can't be reached: ${result.error}"
                        }
                    }
                }) { Text("Save and test") }
                TextButton(onClick = {
                    scope.launch { graph.setServer(""); serverText = graph.api.baseUrl; serverStatus = "Reset to ${graph.api.baseUrl}" }
                }) { Text("Reset") }
            }
            serverStatus?.let { Text(it, Modifier.padding(horizontal = 16.dp, vertical = 4.dp), style = MaterialTheme.typography.bodySmall) }

            SectionHeader("About the data")
            val m = meta
            Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                when {
                    m == null -> Text("Data source details are unavailable offline.", style = MaterialTheme.typography.bodySmall)
                    m.demo -> Text("Demo mode: all teams, matches and news are fictional and generated by StatsMatchFocus for testing.",
                        style = MaterialTheme.typography.bodyMedium)
                    else -> Text("Live data provided under licence by ${m.provider}. Kick-off times are shown in your time zone.",
                        style = MaterialTheme.typography.bodyMedium)
                }
                Text("Times are shown in ${java.time.ZoneId.systemDefault().id}.", style = MaterialTheme.typography.bodySmall)
                Text("Version ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.bodySmall)
                if (BuildConfig.DEBUG) Text("Backend: ${BuildConfig.API_BASE_URL}", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}
