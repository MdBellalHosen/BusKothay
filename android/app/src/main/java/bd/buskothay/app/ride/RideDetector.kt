package bd.buskothay.app.ride

import bd.buskothay.app.data.LatLon

/** One location fix from the phone. */
data class Fix(
    val timeMs: Long,
    val lat: Double,
    val lon: Double,
    val accuracyM: Float,
    val speedMps: Float? = null,
) {
    val latLon get() = LatLon(lat, lon)
}

enum class RideState { IDLE, CANDIDATE, RIDING }

/**
 * Rule-based bus-ride detection (version 1 in the PRD), run on the phone so
 * raw location history never leaves it.
 *
 * - IDLE -> CANDIDATE: moving at vehicle speed close to a known bus route.
 * - CANDIDATE -> RIDING: stayed near the route for 2 minutes and covered 300 m,
 *   at an average speed above walking pace.
 * - RIDING -> IDLE: away from every route for 90 s, or not moving for 10 minutes.
 *
 * Version 2 adds [classifier]: a candidate becomes a ride only when the
 * classifier says "bus" for [RideClassifier.votes] fixes in a row, judged on
 * how the phone moved over the last few minutes (see [RideFeatures]). Without
 * a classifier this is version 1, rules only.
 *
 * Keep in step with server/buskothay/ride_rules.py.
 */
class RideDetector(
    routeLines: List<List<LatLon>>,
    private val params: Params = Params(),
    projection: LocalProjection = LocalProjection(23.78, 90.40),
    private val classifier: RideClassifier? = null,
    private val busStops: List<LatLon> = emptyList(),
) {
    data class Params(
        val nearRouteM: Double = 40.0,
        val vehicleSpeedMps: Double = 3.0,
        val walkingAverageMps: Double = 1.8,
        val confirmAfterMs: Long = 120_000,
        val confirmMinDistanceM: Double = 300.0,
        val candidateOffRouteMs: Long = 30_000,
        val endOffRouteMs: Long = 90_000,
        val endStillMs: Long = 600_000,
        val stillSpeedMps: Double = 0.7,
        val maxAccuracyM: Float = 50f,
    )

    private val lines = routeLines.filter { it.size >= 2 }.map { RouteLine(it, projection) }

    var state: RideState = RideState.IDLE
        private set

    private var last: Fix? = null
    private var candidateStartMs = 0L
    private var candidateDistanceM = 0.0
    private var lastNearRouteMs = 0L
    private var lastMovingMs = 0L
    private val window = ArrayDeque<RideFeatures.WindowFix>()
    private var votes = 0

    /** The classifier's latest "this is a bus" probability, for display and debugging. */
    var lastProbability: Double? = null
        private set

    val hasRoutes: Boolean get() = lines.isNotEmpty()

    fun distanceToNearestRouteM(p: LatLon): Double = lines.minOfOrNull { it.distanceM(p) } ?: Double.MAX_VALUE

    fun reset() {
        state = RideState.IDLE
        last = null
        candidateDistanceM = 0.0
        window.clear()
        votes = 0
    }

    /** Feed one fix; returns the state after it. */
    fun onFix(fix: Fix): RideState {
        if (fix.accuracyM > params.maxAccuracyM) return state
        val prev = last
        if (prev != null && fix.timeMs <= prev.timeMs) return state
        val step = if (prev != null) Geo.haversineM(prev.latLon, fix.latLon) else 0.0
        val dtS = if (prev != null) (fix.timeMs - prev.timeMs) / 1000.0 else 0.0
        val speed = fix.speedMps?.toDouble() ?: if (dtS > 0) step / dtS else 0.0
        last = fix

        val tolerance = params.nearRouteM + minOf(fix.accuracyM.toDouble(), 30.0)
        val near = distanceToNearestRouteM(fix.latLon) <= tolerance
        if (near) lastNearRouteMs = fix.timeMs
        if (speed >= params.stillSpeedMps) lastMovingMs = fix.timeMs
        if (classifier != null && state != RideState.RIDING) {
            window.addLast(RideFeatures.WindowFix(fix.timeMs / 1000.0, fix.lat, fix.lon, fix.speedMps?.toDouble()))
            while (window.isNotEmpty() && fix.timeMs / 1000.0 - window.first().ts > classifier.windowS) {
                window.removeFirst()
            }
        }

        when (state) {
            RideState.IDLE -> if (near && speed >= params.vehicleSpeedMps) {
                state = RideState.CANDIDATE
                candidateStartMs = fix.timeMs
                candidateDistanceM = 0.0
                lastMovingMs = fix.timeMs
            }

            RideState.CANDIDATE -> {
                if (near) candidateDistanceM += step
                val elapsed = fix.timeMs - candidateStartMs
                val average = if (elapsed > 0) candidateDistanceM / (elapsed / 1000.0) else 0.0
                when {
                    fix.timeMs - lastNearRouteMs > params.candidateOffRouteMs -> state = RideState.IDLE
                    elapsed >= params.confirmAfterMs && average < params.walkingAverageMps -> state = RideState.IDLE
                    elapsed >= params.confirmAfterMs && candidateDistanceM >= params.confirmMinDistanceM ->
                        if (classifierAgrees()) state = RideState.RIDING
                }
            }

            RideState.RIDING -> when {
                fix.timeMs - lastNearRouteMs > params.endOffRouteMs -> state = RideState.IDLE
                fix.timeMs - lastMovingMs > params.endStillMs -> state = RideState.IDLE
            }
        }
        if (state == RideState.IDLE) {
            window.clear()
            votes = 0
        }
        return state
    }

    private fun classifierAgrees(): Boolean {
        val c = classifier ?: return true
        val p = c.probability(RideFeatures.compute(window.toList(), busStops))
        lastProbability = p
        votes = if (p >= c.threshold) votes + 1 else 0
        return votes >= c.votes
    }
}
