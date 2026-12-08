package bd.buskothay.app.data

data class LatLon(val lat: Double, val lon: Double)

/** A route's line and stops, from /network (all routes in one download). */
data class NetworkRoute(val id: String, val line: List<LatLon>, val stops: List<LatLon>)

data class DirectionInfo(val direction: Int, val from: String?, val to: String?)

/** A bus company (paribahan) running on a route. */
data class Operator(val name: String, val nameBn: String = "")

data class RouteSummary(
    val id: String,
    val name: String,
    val nameBn: String,
    val color: String,
    val lengthM: Int,
    val directions: List<DirectionInfo>,
    val operators: List<Operator> = emptyList(),
    val aliases: List<String> = emptyList(),
)

data class StopInfo(
    val id: String,
    val name: String,
    val nameBn: String,
    val lat: Double,
    val lon: Double,
    val sM: Int = 0,
    val index: Int = 0,
)

data class RouteDetail(
    val summary: RouteSummary,
    val line: List<LatLon>,
    /** Stops in riding order, keyed by direction (0 or 1). */
    val stops: Map<Int, List<StopInfo>>,
)

data class BusInfo(
    val id: String,
    val routeId: String,
    val direction: Int,
    val lat: Double,
    val lon: Double,
    val speedKmh: Double,
    val riders: Int,
    val confirmed: Boolean,
    val ageS: Double,
    val nextStopId: String?,
    val nextStopEtaS: Int?,
)

data class RouteSnapshot(val routeId: String, val ts: Double, val buses: List<BusInfo>)

data class Arrival(
    val routeId: String,
    val direction: Int,
    val busId: String,
    val etaS: Int,
    val distanceM: Int,
    val confirmed: Boolean,
    val ageS: Double,
)

data class Ack(
    val ok: Boolean,
    val reason: String?,
    val onRoute: Boolean,
    val routeId: String?,
    val direction: Int?,
    val confirmed: Boolean,
)
