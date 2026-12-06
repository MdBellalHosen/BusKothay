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
 * The server confirms the exact route and direction; a car on the same road
 * may still pass these rules, which the server's fusion and the planned
 * learned classifier (version 2) handle.
 */
class RideDetector(
    routeLines: List<List<LatLon>>,
    private val params: Params = Params(),
    projection: LocalProjection = LocalProjection(23.78, 90.40),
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

    val hasRoutes: Boolean get() = lines.isNotEmpty()

    fun distanceToNearestRouteM(p: LatLon): Double = lines.minOfOrNull { it.distanceM(p) } ?: Double.MAX_VALUE

    fun reset() {
        state = RideState.IDLE
        last = null
        candidateDistanceM = 0.0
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
                        state = RideState.RIDING
                }
            }

            RideState.RIDING -> when {
                fix.timeMs - lastNearRouteMs > params.endOffRouteMs -> state = RideState.IDLE
                fix.timeMs - lastMovingMs > params.endStillMs -> state = RideState.IDLE
            }
        }
        return state
    }
}
