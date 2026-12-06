package bd.buskothay.app.ride

import bd.buskothay.app.data.LatLon
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

object Geo {
    const val EARTH_RADIUS_M = 6_371_008.8

    fun haversineM(a: LatLon, b: LatLon): Double {
        val p1 = Math.toRadians(a.lat)
        val p2 = Math.toRadians(b.lat)
        val dp = p2 - p1
        val dl = Math.toRadians(b.lon - a.lon)
        val h = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
        return 2 * EARTH_RADIUS_M * asin(min(1.0, sqrt(h)))
    }
}

/** Flat metre grid around a reference point; accurate at city scale. */
class LocalProjection(private val lat0: Double, private val lon0: Double) {
    private val ky = Math.toRadians(1.0) * Geo.EARTH_RADIUS_M
    private val kx = ky * cos(Math.toRadians(lat0))

    fun x(p: LatLon) = (p.lon - lon0) * kx
    fun y(p: LatLon) = (p.lat - lat0) * ky
}

/** A route line, ready for fast "how far is this point from the line" questions. */
class RouteLine(points: List<LatLon>, private val proj: LocalProjection) {
    private val xs = points.map(proj::x).toDoubleArray()
    private val ys = points.map(proj::y).toDoubleArray()
    private val minX = xs.minOrNull() ?: 0.0
    private val maxX = xs.maxOrNull() ?: 0.0
    private val minY = ys.minOrNull() ?: 0.0
    private val maxY = ys.maxOrNull() ?: 0.0

    fun distanceM(p: LatLon): Double {
        if (xs.size < 2) return Double.MAX_VALUE
        val x = proj.x(p)
        val y = proj.y(p)
        // cheap rejection: far outside the line's bounding box
        val bx = maxOf(minX - x, 0.0, x - maxX)
        val by = maxOf(minY - y, 0.0, y - maxY)
        if (hypot(bx, by) > 2_000) return hypot(bx, by)
        var best = Double.MAX_VALUE
        for (i in 0 until xs.size - 1) {
            val ax = xs[i]
            val ay = ys[i]
            val dx = xs[i + 1] - ax
            val dy = ys[i + 1] - ay
            val l2 = dx * dx + dy * dy
            val t = if (l2 <= 0) 0.0 else (((x - ax) * dx + (y - ay) * dy) / l2).coerceIn(0.0, 1.0)
            val d = hypot(ax + t * dx - x, ay + t * dy - y)
            if (d < best) best = d
        }
        return best
    }
}
