package com.statsmatchfocus

import android.app.Application
import android.util.Log
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.statsmatchfocus.data.ApiClient
import com.statsmatchfocus.data.DeviceSync
import com.statsmatchfocus.data.FollowRepository
import com.statsmatchfocus.data.SettingsStore
import com.statsmatchfocus.data.SportsRepository
import com.statsmatchfocus.data.local.AppDatabase
import com.statsmatchfocus.notifications.AlertNotifier
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking

class SmfApplication : Application() {
    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
        AlertNotifier.createChannels(this)
        graph.start()
    }
}

/** Manual dependency wiring for the whole app. */
class AppGraph(private val app: Application) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val api = ApiClient(BuildConfig.API_BASE_URL)
    private val db = AppDatabase.create(app)
    val settings = SettingsStore(app)
    val sports = SportsRepository(api, db.cache())
    val follows = FollowRepository(db.follows())
    val deviceSync = DeviceSync(api, settings)
    val notifier = AlertNotifier(app, settings, follows)

    init {
        // Apply a saved server address before the first screen loads.
        runBlocking { settings.current().apiBaseUrl }?.let { api.setBaseUrl(it) }
    }

    /** Saves and applies a backend address; blank restores the build default. */
    suspend fun setServer(input: String): Boolean {
        if (input.isBlank()) {
            api.setBaseUrl(BuildConfig.API_BASE_URL)
            settings.setApiBaseUrl(null)
            return true
        }
        if (!api.setBaseUrl(input)) return false
        settings.setApiBaseUrl(api.baseUrl)
        return true
    }

    /** Push needs app/google-services.json at build time (see docs/FIREBASE.md). */
    val pushAvailable: Boolean
        get() = BuildConfig.FIREBASE_CONFIGURED && FirebaseApp.getApps(app).isNotEmpty()

    @OptIn(FlowPreview::class)
    fun start() {
        scope.launch {
            settings.ensureInstallId()
            sports.pruneOldCache()
        }
        refreshPushToken()
        // Mirror follows and alert settings to the backend whenever they change.
        scope.launch {
            combine(follows.follows, settings.settings) { f, s -> f to s }
                .distinctUntilChanged { a, b ->
                    a.first == b.first && a.second.copy(seenAlertKeys = emptyList()) == b.second.copy(seenAlertKeys = emptyList())
                }
                .debounce(800)
                .collect { (f, s) ->
                    deviceSync.sync(f, s).onFailure { Log.i("StatsMatchFocus", "device sync deferred: ${it.message}") }
                }
        }
    }

    fun refreshPushToken() {
        if (!pushAvailable) return
        runCatching {
            FirebaseMessaging.getInstance().token.addOnSuccessListener { token -> onNewPushToken(token) }
        }
    }

    fun onNewPushToken(token: String) {
        scope.launch { settings.setFcmToken(token) }
    }
}
