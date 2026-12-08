package bd.buskothay.app.service

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.location.Location
import android.os.Build
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import bd.buskothay.app.R
import bd.buskothay.app.data.ApiClient
import bd.buskothay.app.data.AppSettings
import bd.buskothay.app.data.LatLon
import bd.buskothay.app.ride.Fix
import bd.buskothay.app.ride.LocalProjection
import bd.buskothay.app.ride.RouteLine
import bd.buskothay.app.ride.RideClassifier
import bd.buskothay.app.ride.RideDetector
import bd.buskothay.app.ride.RideState
import bd.buskothay.app.ui.MainActivity
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import org.json.JSONObject

/** What the sharing service is doing, for the screen and the notification. */
data class SharingStatus(
    val running: Boolean = false,
    val state: RideState = RideState.IDLE,
    val routeId: String? = null,
    val confirmed: Boolean = false,
    val sent: Int = 0,
    val problem: String? = null,
)

/**
 * Foreground service that watches for bus rides and, only while riding,
 * sends the phone's position to the server.
 *
 * Location is checked slowly (every 20 s, balanced power) until the phone
 * looks like it is on a bus, then every 5 s at high accuracy.
 */
class RideSharingService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var settings: AppSettings
    private lateinit var api: ApiClient
    private lateinit var sender: PingSender
    private lateinit var fused: FusedLocationProviderClient
    private var detector: RideDetector? = null
    private var fastUpdates = false
    private val candidateBuffer = ArrayDeque<JSONObject>()
    private var routeLines: Map<String, RouteLine> = emptyMap()
    private var offHintSinceMs: Long? = null

    private val callback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            result.locations.forEach(::onLocation)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        settings = AppSettings(this)
        api = ApiClient({ settings.serverUrl })
        sender = PingSender(api, scope)
        fused = LocationServices.getFusedLocationProviderClient(this)
        createChannel(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION else 0
        ServiceCompat.startForeground(this, NOTIFICATION_ID, buildNotification(getString(R.string.notif_waiting)), type)
        if (!hasLocationPermission()) {
            _status.value = SharingStatus(problem = getString(R.string.problem_no_permission))
            stopSelf()
            return START_NOT_STICKY
        }
        if (!_status.value.running) {
            _status.value = SharingStatus(running = true)
            sender.start()
            scope.launch { loadRoutes() }
            scope.launch {
                combine(sender.lastAck, sender.sent) { ack, sent -> ack to sent }.collect { (ack, sent) ->
                    _status.value = _status.value.copy(
                        sent = sent,
                        routeId = ack?.routeId ?: _status.value.routeId,
                        confirmed = ack?.confirmed ?: _status.value.confirmed,
                    )
                    refreshNotification()
                }
            }
            requestUpdates(fast = false)
        }
        return START_STICKY
    }

    override fun onDestroy() {
        fused.removeLocationUpdates(callback)
        sender.stop()
        scope.cancel()
        _status.value = SharingStatus(running = false)
        super.onDestroy()
    }

    /** Route lines are needed on the phone to tell a bus ride from any other trip. */
    private suspend fun loadRoutes() {
        while (detector == null) {
            runCatching {
                // One request for all routes; there are a few hundred of them.
                val network = api.network()
                val lines: List<List<LatLon>> = network.map { it.line }
                val stops = network.flatMap { it.stops }
                val proj = LocalProjection(23.78, 90.40)
                routeLines = network.associate { it.id to RouteLine(it.line, proj) }
                val classifier = runCatching {
                    RideClassifier.fromJson(assets.open("ride_model.json").bufferedReader().use { it.readText() })
                }.getOrNull()
                detector = RideDetector(lines, classifier = classifier, busStops = stops)
                _status.value = _status.value.copy(problem = null)
            }.onFailure {
                _status.value = _status.value.copy(problem = getString(R.string.problem_server))
                delay(15_000)
            }
        }
    }

    private fun hasLocationPermission() =
        ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED

    @SuppressLint("MissingPermission") // checked in onStartCommand
    private fun requestUpdates(fast: Boolean) {
        if (!hasLocationPermission()) return
        fastUpdates = fast
        fused.removeLocationUpdates(callback)
        val request = if (fast) {
            LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 5_000L)
                .setMinUpdateIntervalMillis(4_000L)
                .build()
        } else {
            LocationRequest.Builder(Priority.PRIORITY_BALANCED_POWER_ACCURACY, 20_000L)
                .setMinUpdateIntervalMillis(10_000L)
                .build()
        }
        fused.requestLocationUpdates(request, callback, Looper.getMainLooper())
    }

    private fun onLocation(location: Location) {
        val d = detector ?: return
        val fix = Fix(
            timeMs = location.time,
            lat = location.latitude,
            lon = location.longitude,
            accuracyM = if (location.hasAccuracy()) location.accuracy else 50f,
            speedMps = if (location.hasSpeed()) location.speed else null,
        )
        val before = d.state
        val after = d.onFix(fix)
        val ping = toPing(location)

        // The rider said which bus they are on: share at once while they are on
        // that bus's road, without waiting minutes for ride detection.
        val hint = settings.busHint
        if (hint != null) {
            ping.put("route_id", hint)
            val line = routeLines[hint]
            val onHinted = line != null && fix.accuracyM <= 50f && line.distanceM(LatLon(fix.lat, fix.lon)) <= 60.0
            if (onHinted) {
                offHintSinceMs = null
                candidateBuffer.forEach(sender::enqueue)
                candidateBuffer.clear()
                sender.enqueue(ping)
                if (!fastUpdates) requestUpdates(true)
                if (_status.value.state != RideState.RIDING || _status.value.routeId != hint) {
                    _status.value = _status.value.copy(state = RideState.RIDING, routeId = hint)
                    refreshNotification()
                }
                return
            }
            val since = offHintSinceMs ?: fix.timeMs.also { offHintSinceMs = it }
            if (fix.timeMs - since > 180_000) { // off that bus's road for 3 minutes: got off
                offHintSinceMs = null
                setBusHint(settings, null)
            }
        }

        when (after) {
            RideState.IDLE -> candidateBuffer.clear()
            RideState.CANDIDATE -> {
                // Kept on the phone until the ride is confirmed, then sent together,
                // so the server can match the route quickly.
                candidateBuffer.addLast(ping)
                while (candidateBuffer.size > 36) candidateBuffer.removeFirst()
            }
            RideState.RIDING -> {
                if (before != RideState.RIDING) {
                    candidateBuffer.forEach(sender::enqueue)
                    candidateBuffer.clear()
                }
                sender.enqueue(ping)
            }
        }
        val wantFast = after != RideState.IDLE
        if (wantFast != fastUpdates) requestUpdates(wantFast)
        if (after != _status.value.state) {
            _status.value = _status.value.copy(
                state = after,
                routeId = if (after == RideState.IDLE) null else _status.value.routeId,
                confirmed = if (after == RideState.IDLE) false else _status.value.confirmed,
            )
            refreshNotification()
        }
    }

    private fun toPing(location: Location): JSONObject {
        val mock = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            location.isMock
        } else {
            @Suppress("DEPRECATION")
            location.isFromMockProvider
        }
        return JSONObject().apply {
            put("device_id", settings.deviceId())
            put("ts", location.time)
            put("lat", location.latitude)
            put("lon", location.longitude)
            put("accuracy_m", if (location.hasAccuracy()) location.accuracy.toDouble() else 50.0)
            if (location.hasSpeed()) put("speed_mps", location.speed.toDouble())
            if (location.hasBearing()) put("bearing", location.bearing.toDouble())
            put("is_mock", mock)
        }
    }

    private fun refreshNotification() {
        val s = _status.value
        val text = when (s.state) {
            RideState.IDLE -> getString(R.string.notif_waiting)
            RideState.CANDIDATE -> getString(R.string.notif_checking)
            RideState.RIDING -> if (s.routeId != null) {
                getString(R.string.notif_sharing_route, s.routeId)
            } else {
                getString(R.string.notif_sharing)
            }
        }
        val manager = getSystemService(NotificationManager::class.java)
        manager.notify(NOTIFICATION_ID, buildNotification(text))
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val pause = PendingIntent.getService(
            this, 1, Intent(this, RideSharingService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_bus)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
            .addAction(0, getString(R.string.action_pause), pause)
            .build()
    }

    companion object {
        private const val CHANNEL_ID = "sharing"
        private const val NOTIFICATION_ID = 7
        private const val ACTION_STOP = "bd.buskothay.app.STOP"

        private val _status = MutableStateFlow(SharingStatus())
        val status: StateFlow<SharingStatus> = _status.asStateFlow()

        /** The bus the rider picked ("I'm on this bus"); the screen shows it, the service clears it when they get off. */
        private val _busHint = MutableStateFlow<String?>(null)
        val busHint: StateFlow<String?> = _busHint.asStateFlow()

        fun setBusHint(settings: AppSettings, routeId: String?) {
            settings.busHint = routeId
            _busHint.value = routeId
        }

        fun loadBusHint(settings: AppSettings) {
            _busHint.value = settings.busHint
        }

        fun start(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, RideSharingService::class.java))
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, RideSharingService::class.java))
        }

        fun createChannel(context: Context) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                context.getString(R.string.notif_channel),
                NotificationManager.IMPORTANCE_LOW,
            )
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }
}
