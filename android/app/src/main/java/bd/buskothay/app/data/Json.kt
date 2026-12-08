package bd.buskothay.app.data

import org.json.JSONArray
import org.json.JSONObject

/** Parsers for the server's JSON (see the API section of the README). */
object Json {

    private fun JSONObject.strOrNull(key: String): String? =
        if (!has(key) || isNull(key)) null else getString(key)

    private fun JSONObject.intOrNull(key: String): Int? =
        if (!has(key) || isNull(key)) null else getInt(key)

    private inline fun <T> JSONArray.mapObjects(block: (JSONObject) -> T): List<T> =
        (0 until length()).map { block(getJSONObject(it)) }

    fun parseRoutes(text: String): List<RouteSummary> = JSONArray(text).mapObjects(::routeSummary)

    /** /network: {"routes": [{"id", "line": [[lat, lon], ...], "stops": [[lat, lon], ...]}]} */
    fun parseNetwork(text: String): List<NetworkRoute> =
        JSONObject(text).getJSONArray("routes").mapObjects { o ->
            NetworkRoute(o.getString("id"), latLonPairs(o.getJSONArray("line")), latLonPairs(o.getJSONArray("stops")))
        }

    private fun latLonPairs(arr: JSONArray): List<LatLon> =
        (0 until arr.length()).map { i -> arr.getJSONArray(i).let { LatLon(it.getDouble(0), it.getDouble(1)) } }

    private fun routeSummary(o: JSONObject) = RouteSummary(
        id = o.getString("id"),
        name = o.getString("name"),
        nameBn = o.optString("name_bn", ""),
        color = o.optString("color", "#1E88E5"),
        lengthM = o.optInt("length_m", 0),
        directions = o.optJSONArray("directions")?.mapObjects {
            DirectionInfo(it.getInt("direction"), it.strOrNull("from"), it.strOrNull("to"))
        } ?: emptyList(),
        operators = o.optJSONArray("operators")?.let { arr ->
            (0 until arr.length()).mapNotNull { i ->
                when (val item = arr.get(i)) {
                    is JSONObject -> Operator(item.optString("name", ""), item.optString("name_bn", ""))
                    is String -> Operator(item)
                    else -> null
                }
            }.filter { it.name.isNotBlank() }
        } ?: emptyList(),
        aliases = o.optJSONArray("aliases")?.let { arr -> (0 until arr.length()).map { arr.getString(it) } } ?: emptyList(),
    )

    private fun stop(o: JSONObject) = StopInfo(
        id = o.getString("id"),
        name = o.getString("name"),
        nameBn = o.optString("name_bn", ""),
        lat = o.getDouble("lat"),
        lon = o.getDouble("lon"),
        sM = o.optInt("s_m", 0),
        index = o.optInt("index", 0),
    )

    fun parseRouteDetail(text: String): RouteDetail {
        val o = JSONObject(text)
        val coords = o.getJSONObject("geometry").getJSONArray("coordinates")
        val line = (0 until coords.length()).map {
            val c = coords.getJSONArray(it)
            LatLon(lat = c.getDouble(1), lon = c.getDouble(0))
        }
        val stopsObj = o.getJSONObject("stops")
        val stops = stopsObj.keys().asSequence().associate { key ->
            key.toInt() to stopsObj.getJSONArray(key).mapObjects(::stop)
        }
        return RouteDetail(routeSummary(o), line, stops)
    }

    fun parseSnapshot(text: String): RouteSnapshot {
        val o = JSONObject(text)
        val buses = o.getJSONArray("buses").mapObjects { b ->
            BusInfo(
                id = b.getString("id"),
                routeId = b.getString("route_id"),
                direction = b.getInt("direction"),
                lat = b.getDouble("lat"),
                lon = b.getDouble("lon"),
                speedKmh = b.optDouble("speed_kmh", 0.0),
                riders = b.optInt("riders", 0),
                confirmed = b.optBoolean("confirmed", false),
                ageS = b.optDouble("age_s", 0.0),
                nextStopId = b.strOrNull("next_stop_id"),
                nextStopEtaS = b.intOrNull("next_stop_eta_s"),
            )
        }
        return RouteSnapshot(o.getString("route_id"), o.optDouble("ts", 0.0), buses)
    }

    fun parseArrivals(text: String): List<Arrival> =
        JSONObject(text).getJSONArray("arrivals").mapObjects { a ->
            Arrival(
                routeId = a.getString("route_id"),
                direction = a.getInt("direction"),
                busId = a.getString("bus_id"),
                etaS = a.getInt("eta_s"),
                distanceM = a.optInt("distance_m", 0),
                confirmed = a.optBoolean("confirmed", false),
                ageS = a.optDouble("age_s", 0.0),
            )
        }

    fun parseAck(o: JSONObject) = Ack(
        ok = o.optBoolean("ok", false),
        reason = o.strOrNull("reason"),
        onRoute = o.optBoolean("on_route", false),
        routeId = o.strOrNull("route_id"),
        direction = o.intOrNull("direction"),
        confirmed = o.optBoolean("confirmed", false),
    )

    /** Acks come back as one object for a single ping, or a list for a batch. */
    fun parseAcks(text: String): List<Ack> {
        val trimmed = text.trimStart()
        return if (trimmed.startsWith("[")) JSONArray(trimmed).mapObjects(::parseAck)
        else listOf(parseAck(JSONObject(trimmed)))
    }
}
