package com.statsmatchfocus.notifications

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.statsmatchfocus.MainActivity
import com.statsmatchfocus.R
import com.statsmatchfocus.core.AlertDecision
import com.statsmatchfocus.core.AlertDeduplicator
import com.statsmatchfocus.core.AlertKinds
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.IncomingAlert
import com.statsmatchfocus.data.FollowRepository
import com.statsmatchfocus.data.SettingsStore

/** Builds notifications from data-only FCM messages. */
class AlertNotifier(
    private val context: Context,
    private val settings: SettingsStore,
    private val follows: FollowRepository,
) {
    private val dedup = AlertDeduplicator()
    @Volatile private var restored = false

    suspend fun handle(data: Map<String, String>): AlertDecision {
        val alert = IncomingAlert.fromData(data) ?: return AlertDecision.Drop("not a match alert")
        val s = settings.current()
        if (!restored) {
            dedup.restore(s.seenAlertKeys)
            restored = true
        }
        val muted = follows.all().filter { it.kind == FollowKind.MATCH && it.muted }.map { it.id }.toSet()
        val decision = dedup.decide(alert, s.alertsEnabled, muted)
        if (decision is AlertDecision.Show) {
            post(alert, decision)
            settings.setSeenAlertKeys(dedup.keys())
        }
        return decision
    }

    @SuppressLint("MissingPermission") // checked just below for Android 13+
    private fun post(alert: IncomingAlert, decision: AlertDecision.Show) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val uri = Uri.parse(alert.deepLink ?: "statsmatchfocus://match/${alert.matchId}")
        val intent = Intent(Intent.ACTION_VIEW, uri, context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val pending = PendingIntent.getActivity(
            context, AlertDeduplicator.notificationId(decision.tag), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val title = if (alert.isDemo) "${alert.title} · Demo" else alert.title
        val notification = NotificationCompat.Builder(context, channelFor(alert))
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(alert.body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(alert.body))
            .setContentIntent(pending)
            .setAutoCancel(true)
            .setCategory(NotificationCompat.CATEGORY_EVENT)
            .setOnlyAlertOnce(decision.replaces)
            .setGroup("match:${alert.matchId}")
            .build()
        // Same tag + id as the original alert, so a correction replaces it in place.
        NotificationManagerCompat.from(context).notify(decision.tag, AlertDeduplicator.notificationId(decision.tag), notification)
    }

    private fun channelFor(alert: IncomingAlert): String = when {
        alert.correctsKey != null -> CHANNEL_CORRECTIONS
        alert.kind in setOf(AlertKinds.GOAL, AlertKinds.TOUCHDOWN, AlertKinds.OTHER_SCORE, "score_correction") -> CHANNEL_SCORES
        alert.kind == AlertKinds.STATUS_CHANGE -> CHANNEL_STATUS
        else -> CHANNEL_EVENTS
    }

    companion object {
        const val CHANNEL_SCORES = "scores"
        const val CHANNEL_EVENTS = "match_events"
        const val CHANNEL_CORRECTIONS = "corrections"
        const val CHANNEL_STATUS = "schedule_changes"

        fun createChannels(context: Context) {
            val manager = context.getSystemService(NotificationManager::class.java) ?: return
            listOf(
                NotificationChannel(CHANNEL_SCORES, "Goals and scores", NotificationManager.IMPORTANCE_HIGH),
                NotificationChannel(CHANNEL_EVENTS, "Kick-offs, cards and final scores", NotificationManager.IMPORTANCE_DEFAULT),
                NotificationChannel(CHANNEL_CORRECTIONS, "Corrections (e.g. goal ruled out by VAR)", NotificationManager.IMPORTANCE_DEFAULT),
                NotificationChannel(CHANNEL_STATUS, "Postponed, cancelled or rescheduled", NotificationManager.IMPORTANCE_LOW),
            ).forEach(manager::createNotificationChannel)
        }
    }
}
