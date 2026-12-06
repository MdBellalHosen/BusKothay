package bd.buskothay.app.data

import android.content.Context
import bd.buskothay.app.BuildConfig
import java.time.LocalDate
import java.util.UUID

/** Small key-value settings. Nothing personal is stored. */
class AppSettings(context: Context) {

    private val prefs = context.applicationContext.getSharedPreferences("buskothay", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString(KEY_SERVER, null) ?: BuildConfig.DEFAULT_SERVER_URL
        set(value) = prefs.edit().putString(KEY_SERVER, normalizeUrl(value)).apply()

    var onboardingDone: Boolean
        get() = prefs.getBoolean(KEY_ONBOARDING, false)
        set(value) = prefs.edit().putBoolean(KEY_ONBOARDING, value).apply()

    var selectedRouteId: String?
        get() = prefs.getString(KEY_ROUTE, null)
        set(value) = prefs.edit().putString(KEY_ROUTE, value).apply()

    var selectedStopId: String?
        get() = prefs.getString(KEY_STOP, null)
        set(value) = prefs.edit().putString(KEY_STOP, value).apply()

    /**
     * A random ID that changes every day, so the server can follow one ride
     * without being able to link today's rides to tomorrow's.
     */
    fun deviceId(today: LocalDate = LocalDate.now()): String {
        val day = today.toString()
        val saved = prefs.getString(KEY_DEVICE_ID, null)
        if (saved != null && prefs.getString(KEY_DEVICE_DAY, null) == day) return saved
        val fresh = "d-" + UUID.randomUUID().toString().replace("-", "").take(16)
        prefs.edit().putString(KEY_DEVICE_ID, fresh).putString(KEY_DEVICE_DAY, day).apply()
        return fresh
    }

    companion object {
        private const val KEY_SERVER = "server_url"
        private const val KEY_ONBOARDING = "onboarding_done"
        private const val KEY_ROUTE = "route_id"
        private const val KEY_STOP = "stop_id"
        private const val KEY_DEVICE_ID = "device_id"
        private const val KEY_DEVICE_DAY = "device_id_day"

        fun normalizeUrl(raw: String): String {
            var url = raw.trim().trimEnd('/')
            if (url.isNotEmpty() && !url.startsWith("http://") && !url.startsWith("https://")) {
                url = "http://$url"
            }
            return url
        }
    }
}
