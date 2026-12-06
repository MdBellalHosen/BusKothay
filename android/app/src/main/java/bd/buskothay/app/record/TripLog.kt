package bd.buskothay.app.record

import org.json.JSONObject
import java.io.File

/** Travel modes a tester can label a trip with (must match server/buskothay/labelled.py). */
val TRIP_LABELS = listOf("bus", "rickshaw", "cng", "car", "motorbike", "walk", "other")

/**
 * Writes one labelled trip as JSON Lines: a meta line, then fixes and
 * "bus at stop" taps as they happen, then an end line. Each line is flushed
 * at once, so a crash loses at most one fix.
 */
class TripLogWriter(
    val file: File,
    label: String,
    routeId: String?,
    startedMs: Long,
    appVersion: String,
    busName: String = "",
) {
    var fixes = 0
        private set
    var stops = 0
        private set

    init {
        require(label in TRIP_LABELS) { "unknown label $label" }
        file.parentFile?.mkdirs()
        file.writeText("")
        write(
            JSONObject()
                .put("type", "meta")
                .put("version", 1)
                .put("label", label)
                .put("route_id", routeId ?: JSONObject.NULL)
                .put("bus_name", busName.trim().take(60))
                .put("started", startedMs)
                .put("app_version", appVersion),
        )
    }

    fun fix(timeMs: Long, lat: Double, lon: Double, accuracyM: Float, speedMps: Float?) {
        val o = JSONObject()
            .put("type", "fix")
            .put("ts", timeMs)
            .put("lat", lat)
            .put("lon", lon)
            .put("accuracy_m", accuracyM.toDouble())
        if (speedMps != null) o.put("speed_mps", speedMps.toDouble())
        write(o)
        fixes++
    }

    fun stop(timeMs: Long, lat: Double, lon: Double) {
        write(JSONObject().put("type", "stop").put("ts", timeMs).put("lat", lat).put("lon", lon))
        stops++
    }

    fun end(timeMs: Long) {
        write(JSONObject().put("type", "end").put("ts", timeMs))
    }

    private fun write(o: JSONObject) {
        file.appendText(o.toString() + "\n")
    }

    companion object {
        fun folder(filesDir: File) = File(filesDir, "trips")

        /** e.g. 20270210-081500-bus.jsonl */
        fun fileName(startedMs: Long, label: String): String {
            val fmt = java.text.SimpleDateFormat("yyyyMMdd-HHmmss", java.util.Locale.US)
            return "${fmt.format(java.util.Date(startedMs))}-$label.jsonl"
        }
    }
}
