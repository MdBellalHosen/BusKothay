package bd.buskothay.app.record

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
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
import bd.buskothay.app.BuildConfig
import bd.buskothay.app.R
import bd.buskothay.app.ui.MainActivity
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

data class RecorderStatus(
    val recording: Boolean = false,
    val label: String? = null,
    val fileName: String? = null,
    val startedMs: Long = 0,
    val fixes: Int = 0,
    val stops: Int = 0,
)

/**
 * Records a labelled trip for the pilot: a GPS fix every 5 s at high accuracy,
 * plus a "bus at stop" mark whenever the tester taps the button.
 * Runs separately from ride sharing, so testers can record any trip.
 */
class TripRecorderService : Service() {

    private val fused by lazy { LocationServices.getFusedLocationProviderClient(this) }
    private var writer: TripLogWriter? = null
    private var lastLocation: Location? = null

    private val callback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            val w = writer ?: return
            for (loc in result.locations) {
                lastLocation = loc
                w.fix(
                    loc.time,
                    loc.latitude,
                    loc.longitude,
                    if (loc.hasAccuracy()) loc.accuracy else 50f,
                    if (loc.hasSpeed()) loc.speed else null,
                )
            }
            publish()
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> start(
                intent.getStringExtra(EXTRA_LABEL) ?: "other",
                intent.getStringExtra(EXTRA_ROUTE),
                intent.getStringExtra(EXTRA_BUS_NAME) ?: "",
            )
            ACTION_STOP_TAP -> markStop()
            ACTION_FINISH -> {
                stopSelf()
                return START_NOT_STICKY
            }
        }
        return START_NOT_STICKY
    }

    @SuppressLint("MissingPermission") // checked below
    private fun start(label: String, routeId: String?, busName: String) {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION else 0
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification(label), type)
        if (writer != null) return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            stopSelf()
            return
        }
        val now = System.currentTimeMillis()
        val file = TripLogWriter.folder(filesDir).resolve(TripLogWriter.fileName(now, label))
        writer = TripLogWriter(file, label, routeId, now, BuildConfig.VERSION_NAME, busName)
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 5_000L)
            .setMinUpdateIntervalMillis(4_000L)
            .build()
        fused.requestLocationUpdates(request, callback, Looper.getMainLooper())
        _status.value = RecorderStatus(recording = true, label = label, fileName = file.name, startedMs = now)
    }

    private fun markStop() {
        val w = writer ?: return
        val loc = lastLocation ?: return
        w.stop(System.currentTimeMillis(), loc.latitude, loc.longitude)
        publish()
    }

    private fun publish() {
        val w = writer ?: return
        _status.value = _status.value.copy(fixes = w.fixes, stops = w.stops)
    }

    override fun onDestroy() {
        fused.removeLocationUpdates(callback)
        writer?.end(System.currentTimeMillis())
        writer = null
        _status.value = RecorderStatus()
        _savedVersion.value += 1
        super.onDestroy()
    }

    private fun notification(label: String): Notification {
        val open = PendingIntent.getActivity(
            this, 2, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val tap = PendingIntent.getService(
            this, 3, Intent(this, TripRecorderService::class.java).setAction(ACTION_STOP_TAP),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val finish = PendingIntent.getService(
            this, 4, Intent(this, TripRecorderService::class.java).setAction(ACTION_FINISH),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_bus)
            .setContentTitle(getString(R.string.recorder_notif_title))
            .setContentText(getString(R.string.recorder_notif_text, label))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
        if (label == "bus") builder.addAction(0, getString(R.string.recorder_bus_at_stop), tap)
        builder.addAction(0, getString(R.string.recorder_finish), finish)
        return builder.build()
    }

    companion object {
        private const val CHANNEL_ID = "sharing" // created by RideSharingService.createChannel
        private const val NOTIFICATION_ID = 8
        private const val ACTION_START = "bd.buskothay.app.record.START"
        private const val ACTION_STOP_TAP = "bd.buskothay.app.record.STOP_TAP"
        private const val ACTION_FINISH = "bd.buskothay.app.record.FINISH"
        private const val EXTRA_LABEL = "label"
        private const val EXTRA_ROUTE = "route"
        private const val EXTRA_BUS_NAME = "bus_name"

        private val _status = MutableStateFlow(RecorderStatus())
        val status: StateFlow<RecorderStatus> = _status.asStateFlow()

        /** Bumped each time a recording is finished, so the file list can refresh. */
        private val _savedVersion = MutableStateFlow(0)
        val savedVersion: StateFlow<Int> = _savedVersion.asStateFlow()

        fun start(context: Context, label: String, routeId: String?, busName: String = "") {
            val intent = Intent(context, TripRecorderService::class.java)
                .setAction(ACTION_START)
                .putExtra(EXTRA_LABEL, label)
                .putExtra(EXTRA_ROUTE, routeId)
                .putExtra(EXTRA_BUS_NAME, busName)
            ContextCompat.startForegroundService(context, intent)
        }

        fun markStop(context: Context) {
            context.startService(Intent(context, TripRecorderService::class.java).setAction(ACTION_STOP_TAP))
        }

        fun finish(context: Context) {
            context.stopService(Intent(context, TripRecorderService::class.java))
        }
    }
}
