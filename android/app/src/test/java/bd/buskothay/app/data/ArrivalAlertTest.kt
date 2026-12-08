package bd.buskothay.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.file.Files

class ArrivalAlertTest {
    private fun arrival(route: String, etaS: Int, ageS: Double = 5.0) =
        Arrival(route, 0, "$route-$etaS", etaS, 1000, true, ageS)

    @Test
    fun ringsForTheSoonestBusOnTheChosenRoute() {
        val list = listOf(arrival("raida", 60), arrival("ramjan", 280), arrival("ramjan", 200), arrival("ramjan", 900))
        assertEquals(200, ArrivalAlert.due(list, "ramjan", 300)?.etaS)
    }

    @Test
    fun waitsWhileTheBusIsStillFar() {
        assertNull(ArrivalAlert.due(listOf(arrival("ramjan", 420)), "ramjan", 300))
    }

    @Test
    fun ignoresBusesNotHeardFromForLong() {
        assertNull(ArrivalAlert.due(listOf(arrival("ramjan", 120, ageS = 300.0)), "ramjan", 300))
    }

    @Test
    fun anyRouteWhenNoneIsChosen() {
        assertEquals("raida", ArrivalAlert.due(listOf(arrival("raida", 100)), null, 300)?.routeId)
    }
}

class ResponseCacheTest {
    @Test
    fun keepsRouteDataButNotLiveData() {
        assertTrue(ResponseCache.cacheable("/routes"))
        assertTrue(ResponseCache.cacheable("/routes/ramjan"))
        assertTrue(ResponseCache.cacheable("/network"))
        assertFalse(ResponseCache.cacheable("/routes/ramjan/buses"))
        assertFalse(ResponseCache.cacheable("/stops/x/eta"))
    }

    @Test
    fun returnsTheLastSavedAnswer() {
        val dir = Files.createTempDirectory("cache").toFile()
        val cache = ResponseCache(dir)
        assertNull(cache.get("/routes"))
        cache.put("/routes", "[1]")
        cache.put("/routes", "[2]")
        assertEquals("[2]", cache.get("/routes"))
        assertEquals("routes_ramjan.json", ResponseCache.fileName("/routes/ramjan"))
    }
}
