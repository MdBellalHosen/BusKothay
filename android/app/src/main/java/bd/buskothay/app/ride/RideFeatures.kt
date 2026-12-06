package bd.buskothay.app.ride

import bd.buskothay.app.data.LatLon
import org.json.JSONObject
import kotlin.math.exp
import kotlin.math.sqrt

/**
 * Ride detection v2: the same eight features as server/buskothay/ride_features.py,
 * in the same order, with the same thresholds. ride_test_vectors.json (made by
 * ml/train_ride_classifier.py) checks that both give identical numbers.
 */
object RideFeatures {
    val NAMES = listOf(
        "mean_speed", "std_speed", "p90_speed", "stopped_share",
        "stops_per_km", "bus_stop_share", "mean_stop_s", "accel_std",
    )
    const val STOP_SPEED_MPS = 0.7
    const val MIN_STOP_S = 10.0
    const val NEAR_STOP_M = 50.0
    const val MAX_STOP_S = 120.0

    data class WindowFix(val ts: Double, val lat: Double, val lon: Double, val speed: Double?)

    private fun std(values: List<Double>): Double {
        if (values.size < 2) return 0.0
        val m = values.sum() / values.size
        return sqrt(values.sumOf { (it - m) * (it - m) } / values.size)
    }

    fun compute(fixes: List<WindowFix>, busStops: List<LatLon>): DoubleArray {
        if (fixes.size < 2) return doubleArrayOf(0.0, 0.0, 0.0, 1.0, 0.0, 0.5, 0.0, 0.0)
        val speeds = ArrayList<Double>(fixes.size)
        var distance = 0.0
        for (i in fixes.indices) {
            val f = fixes[i]
            var step = 0.0
            if (i > 0) {
                val p = fixes[i - 1]
                step = Geo.haversineM(LatLon(p.lat, p.lon), LatLon(f.lat, f.lon))
                distance += step
            }
            speeds += when {
                f.speed != null -> maxOf(f.speed, 0.0)
                i > 0 && f.ts > fixes[i - 1].ts -> step / (f.ts - fixes[i - 1].ts)
                else -> 0.0
            }
        }
        val meanSpeed = speeds.sum() / speeds.size
        val stdSpeed = std(speeds)
        val ordered = speeds.sorted()
        val p90 = ordered[(0.9 * (ordered.size - 1)).toInt()]
        val stoppedShare = speeds.count { it < STOP_SPEED_MPS }.toDouble() / speeds.size

        // stop events: runs of stopped fixes lasting at least MIN_STOP_S
        data class StopEvent(val duration: Double, val lat: Double, val lon: Double)
        val stops = ArrayList<StopEvent>()
        var runStart = -1
        for (i in 0..fixes.size) {
            val stopped = i < fixes.size && speeds[i] < STOP_SPEED_MPS
            if (stopped && runStart < 0) {
                runStart = i
            } else if (!stopped && runStart >= 0) {
                val run = fixes.subList(runStart, i)
                val duration = run.last().ts - run.first().ts
                if (duration >= MIN_STOP_S) {
                    stops += StopEvent(
                        minOf(duration, MAX_STOP_S),
                        run.sumOf { it.lat } / run.size,
                        run.sumOf { it.lon } / run.size,
                    )
                }
                runStart = -1
            }
        }
        val km = maxOf(distance / 1000.0, 0.2)
        val stopsPerKm = stops.size / km
        val busStopShare: Double
        val meanStopS: Double
        if (stops.isNotEmpty()) {
            val atBusStop = stops.count { s ->
                busStops.any { b -> Geo.haversineM(LatLon(s.lat, s.lon), b) <= NEAR_STOP_M }
            }
            busStopShare = atBusStop.toDouble() / stops.size
            meanStopS = stops.sumOf { it.duration } / stops.size
        } else {
            busStopShare = 0.5
            meanStopS = 0.0
        }
        val accels = ArrayList<Double>()
        for (i in 1 until fixes.size) {
            val dt = fixes[i].ts - fixes[i - 1].ts
            if (dt > 0) accels += (speeds[i] - speeds[i - 1]) / dt
        }
        return doubleArrayOf(meanSpeed, stdSpeed, p90, stoppedShare, stopsPerKm, busStopShare, meanStopS, std(accels))
    }
}

/** Standardise, then logistic regression. Loaded from assets/ride_model.json. */
class RideClassifier(
    private val mean: DoubleArray,
    private val scale: DoubleArray,
    private val weights: DoubleArray,
    private val bias: Double,
    val threshold: Double,
    val windowS: Double,
    val votes: Int,
) {
    fun probability(features: DoubleArray): Double {
        var z = bias
        for (i in features.indices) {
            val s = if (scale[i] > 0) scale[i] else 1.0
            z += weights[i] * (features[i] - mean[i]) / s
        }
        z = z.coerceIn(-30.0, 30.0)
        return 1.0 / (1.0 + exp(-z))
    }

    companion object {
        fun fromJson(text: String): RideClassifier {
            val o = JSONObject(text)
            val names = o.getJSONArray("features")
            require((0 until names.length()).map { names.getString(it) } == RideFeatures.NAMES) {
                "model features do not match the app"
            }
            fun arr(key: String): DoubleArray {
                val a = o.getJSONArray(key)
                return DoubleArray(a.length()) { a.getDouble(it) }
            }
            return RideClassifier(
                mean = arr("mean"),
                scale = arr("scale"),
                weights = arr("weights"),
                bias = o.getDouble("bias"),
                threshold = o.optDouble("threshold", 0.7),
                windowS = o.optDouble("window_s", 300.0),
                votes = o.optInt("votes", 6),
            )
        }
    }
}
