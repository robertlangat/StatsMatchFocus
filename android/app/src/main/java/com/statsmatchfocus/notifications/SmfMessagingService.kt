package com.statsmatchfocus.notifications

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.statsmatchfocus.SmfApplication
import kotlinx.coroutines.runBlocking

/** Receives data-only alerts from the backend (also while the app is in the background). */
class SmfMessagingService : FirebaseMessagingService() {
    private val graph get() = (application as SmfApplication).graph

    override fun onNewToken(token: String) {
        graph.onNewPushToken(token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        // onMessageReceived runs on a background thread with a short budget;
        // the work is local (DataStore + Room reads, one notify call).
        runBlocking { graph.notifier.handle(message.data) }
    }
}
