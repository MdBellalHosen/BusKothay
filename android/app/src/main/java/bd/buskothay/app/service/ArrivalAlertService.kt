package bd.buskothay.app.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import bd.buskothay.app.R
import bd.buskothay.app.data.ApiClient
import bd.buskothay.app.data.AppSettings
import bd.buskothay.app.data.ArrivalAlert
import bd.buskothay.app.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** The alert the rider has set, for the screen. */
data class AlertRequest(val stopId: String, val stopName: String, val routeId: String?, val routeName: String)

/**
 * "Tell me when the bus is 5 minutes away": checks the stop's arrivals every
 * 20 s, even with the app closed, rings once when a bus is close enough, then
 * stops. Gives up after an hour so it never runs for ever.
 */
class ArrivalAlertService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var api: ApiClient
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val settings = AppSettings(this)
        api = ApiClient({ settings.serverUrl })
        createChannels(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_CANCEL) {
            stopSelf()
            return START_NOT_STICKY
        }
        val stopId = intent?.getStringExtra(EXTRA_STOP_ID)
        if (intent == null || stopId == null) {
            stopSelf()
            return START_NOT_STICKY
        }
        val request = AlertRequest(
            stopId = stopId,
            stopName = intent.getStringExtra(EXTRA_STOP_NAME).orEmpty(),
            routeId = intent.getStringExtra(EXTRA_ROUTE_ID),
            routeName = intent.getStringExtra(EXTRA_ROUTE_NAME).orEmpty(),
        )
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        } else {
            0
        }
        ServiceCompat.startForeground(this, WATCH_ID, watchingNotification(request), type)
        _active.value = request
        job?.cancel()
        job = scope.launch { watch(request) }
        return START_NOT_STICKY
    }

    private suspend fun watch(r: AlertRequest) {
        val until = System.currentTimeMillis() + MAX_WATCH_MS
        val thresholdS = ArrivalAlert.DEFAULT_MINUTES * 60
        while (scope.isActive && System.currentTimeMillis() < until) {
            val arrivals = runCatching { api.stopArrivals(r.stopId) }.getOrNull()
            val due = arrivals?.let { ArrivalAlert.due(it, r.routeId, thresholdS) }
            if (due != null) {
                ring(r, due.etaS)
                break
            }
            delay(POLL_MS)
        }
        stopSelf()
    }

    private fun ring(r: AlertRequest, etaS: Int) {
        val minutes = (etaS + 59) / 60
        val text = if (etaS < 60) {
            getString(R.string.alert_bus_now, r.routeName, r.stopName)
        } else {
            getString(R.string.alert_bus_minutes, r.routeName, minutes, r.stopName)
        }
        val notification = NotificationCompat.Builder(this, ALERT_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_bus)
            .setContentTitle(getString(R.string.alert_bus_title))
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setAutoCancel(true)
            .setContentIntent(openApp())
            .build()
        runCatching { getSystemService(NotificationManager::class.java).notify(RING_ID, notification) }
    }

    private fun openApp(): PendingIntent = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
    )

    private fun watchingNotification(r: AlertRequest): Notification {
        val cancel = PendingIntent.getService(
            this, 2, Intent(this, ArrivalAlertService::class.java).setAction(ACTION_CANCEL),
            PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, WATCH_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_bus)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(R.string.alert_watching, r.routeName, r.stopName))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp())
            .addAction(0, getString(R.string.alert_cancel), cancel)
            .build()
    }

    override fun onDestroy() {
        scope.cancel()
        _active.value = null
        super.onDestroy()
    }

    companion object {
        private const val WATCH_CHANNEL = "alert_watch"
        private const val ALERT_CHANNEL = "bus_alert"
        private const val WATCH_ID = 11
        private const val RING_ID = 12
        private const val POLL_MS = 20_000L
        private const val MAX_WATCH_MS = 60 * 60 * 1000L
        private const val ACTION_CANCEL = "bd.buskothay.app.CANCEL_ALERT"
        private const val EXTRA_STOP_ID = "stop_id"
        private const val EXTRA_STOP_NAME = "stop_name"
        private const val EXTRA_ROUTE_ID = "route_id"
        private const val EXTRA_ROUTE_NAME = "route_name"

        private val _active = MutableStateFlow<AlertRequest?>(null)
        val active: StateFlow<AlertRequest?> = _active.asStateFlow()

        fun start(context: Context, r: AlertRequest) {
            val intent = Intent(context, ArrivalAlertService::class.java)
                .putExtra(EXTRA_STOP_ID, r.stopId)
                .putExtra(EXTRA_STOP_NAME, r.stopName)
                .putExtra(EXTRA_ROUTE_ID, r.routeId)
                .putExtra(EXTRA_ROUTE_NAME, r.routeName)
            ContextCompat.startForegroundService(context, intent)
        }

        fun cancel(context: Context) {
            context.stopService(Intent(context, ArrivalAlertService::class.java))
        }

        fun createChannels(context: Context) {
            val nm = context.getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(
                NotificationChannel(WATCH_CHANNEL, context.getString(R.string.alert_channel_watch), NotificationManager.IMPORTANCE_LOW),
            )
            nm.createNotificationChannel(
                NotificationChannel(ALERT_CHANNEL, context.getString(R.string.alert_channel_bus), NotificationManager.IMPORTANCE_HIGH),
            )
        }
    }
}
