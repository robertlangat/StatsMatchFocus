package com.statsmatchfocus.ui.components

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import com.statsmatchfocus.AppGraph
import kotlinx.coroutines.launch

/**
 * Returns an action that turns alerts on. On Android 13+ it asks for the
 * notification permission the first time, as the user enables alerts, rather
 * than at app start.
 */
@Composable
fun rememberEnableAlerts(graph: AppGraph, onDenied: () -> Unit = {}): () -> Unit {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        scope.launch {
            graph.settings.markPermissionAsked()
            graph.settings.setAlertsEnabled(granted)
            if (granted) graph.refreshPushToken() else onDenied()
        }
    }
    return {
        val needsPermission = Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        if (needsPermission) {
            launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            scope.launch {
                graph.settings.setAlertsEnabled(true)
                graph.refreshPushToken()
            }
        }
    }
}
