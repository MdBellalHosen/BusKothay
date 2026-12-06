package bd.buskothay.app.ride

import bd.buskothay.app.data.LatLon
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RideDetectorTest {

    // A straight east-west road in Dhaka, about 4.6 km long.
    private val road = listOf(LatLon(23.75, 90.37), LatLon(23.75, 90.415))
    private val metresPerDegLon = 111_195.0 * Math.cos(Math.toRadians(23.75))

    private fun onRoad(xM: Double, offsetM: Double = 0.0) =
        LatLon(23.75 + offsetM / 111_195.0, 90.37 + xM / metresPerDegLon)

    private fun fix(t: Long, p: LatLon, speed: Float? = null, acc: Float = 10f) =
        Fix(t * 1000, p.lat, p.lon, acc, speed)

    @Test
    fun busRideIsDetectedAfterTwoMinutes() {
        val d = RideDetector(listOf(road))
        var x = 100.0
        var seenRiding = -1L
        for (t in 0L..300L step 5) {
            // stop-and-go: 7 m/s, with a 20 s stop every minute
            val moving = (t % 60) < 40
            if (moving) x += 7.0 * 5
            val state = d.onFix(fix(t, onRoad(x), if (moving) 7f else 0f))
            if (state == RideState.RIDING && seenRiding < 0) seenRiding = t
        }
        assertTrue("never detected", seenRiding >= 0)
        assertTrue("detected too early at $seenRiding s", seenRiding >= 120)
        assertTrue("detected too late at $seenRiding s", seenRiding <= 180)
    }

    @Test
    fun walkingAlongTheRoadIsNotARide() {
        val d = RideDetector(listOf(road))
        var x = 0.0
        for (t in 0L..600L step 5) {
            x += 1.3 * 5
            assertEquals(RideState.IDLE, d.onFix(fix(t, onRoad(x), 1.3f)))
        }
    }

    @Test
    fun aRickshawBurstThatStaysSlowIsDropped() {
        val d = RideDetector(listOf(road))
        var x = 0.0
        var state = RideState.IDLE
        for (t in 0L..240L step 5) {
            val speed = if (t < 10) 4.0 else 0.6 // brief burst, then crawling
            x += speed * 5
            state = d.onFix(fix(t, onRoad(x), speed.toFloat()))
        }
        assertEquals(RideState.IDLE, state)
    }

    @Test
    fun movingFastAwayFromEveryRouteIsNotARide() {
        val d = RideDetector(listOf(road))
        var x = 0.0
        for (t in 0L..300L step 5) {
            x += 8.0 * 5
            assertEquals(RideState.IDLE, d.onFix(fix(t, onRoad(x, offsetM = 400.0), 8f)))
        }
    }

    @Test
    fun rideEndsAfterLeavingTheRoute() {
        val d = RideDetector(listOf(road))
        var x = 0.0
        var t = 0L
        while (t <= 200) {
            x += 6.0 * 5
            d.onFix(fix(t, onRoad(x), 6f))
            t += 5
        }
        assertEquals(RideState.RIDING, d.state)
        // got off and walked 300 m away from the road
        var off = 0.0
        while (t <= 400) {
            off = minOf(off + 1.3 * 5, 300.0)
            d.onFix(fix(t, onRoad(x, offsetM = off), 1.3f))
            t += 5
        }
        assertEquals(RideState.IDLE, d.state)
    }

    @Test
    fun longJamDoesNotEndTheRide() {
        val d = RideDetector(listOf(road))
        var x = 0.0
        var t = 0L
        while (t <= 200) {
            x += 6.0 * 5
            d.onFix(fix(t, onRoad(x), 6f))
            t += 5
        }
        // stuck for 8 minutes, then moves on
        while (t <= 200 + 480) {
            d.onFix(fix(t, onRoad(x), 0f))
            t += 5
        }
        assertEquals(RideState.RIDING, d.state)
    }

    @Test
    fun inaccurateFixesAreIgnored() {
        val d = RideDetector(listOf(road))
        assertEquals(RideState.IDLE, d.onFix(fix(0, onRoad(0.0), 10f, acc = 200f)))
        assertEquals(RideState.IDLE, d.state)
    }

    @Test
    fun distanceToRoute() {
        val d = RideDetector(listOf(road))
        assertEquals(0.0, d.distanceToNearestRouteM(onRoad(1000.0)), 1.0)
        assertEquals(250.0, d.distanceToNearestRouteM(onRoad(1000.0, offsetM = 250.0)), 2.0)
    }
}
