package bd.buskothay.app.ride

import bd.buskothay.app.data.LatLon
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * The app must compute exactly what the Python training code computed.
 * ride_test_vectors.json is written by ml/train_ride_classifier.py.
 */
class RideFeaturesTest {

    private val model = RideClassifier.fromJson(File("src/main/assets/ride_model.json").readText())

    private fun vectors(): JSONObject {
        val text = javaClass.classLoader!!.getResourceAsStream("ride_test_vectors.json")!!
            .bufferedReader().use { it.readText() }
        return JSONObject(text)
    }

    @Test
    fun featuresAndProbabilitiesMatchPython() {
        val data = vectors()
        val stopsJson = data.getJSONArray("bus_stops")
        val stops = (0 until stopsJson.length()).map {
            val s = stopsJson.getJSONArray(it)
            LatLon(s.getDouble(0), s.getDouble(1))
        }
        val cases = data.getJSONArray("cases")
        assertTrue(cases.length() > 0)
        for (c in 0 until cases.length()) {
            val case = cases.getJSONObject(c)
            val fx = case.getJSONArray("fixes")
            val fixes = (0 until fx.length()).map {
                val f = fx.getJSONArray(it)
                RideFeatures.WindowFix(f.getDouble(0), f.getDouble(1), f.getDouble(2), if (f.isNull(3)) null else f.getDouble(3))
            }
            val expected = case.getJSONArray("features")
            val got = RideFeatures.compute(fixes, stops)
            for (i in got.indices) {
                val e = expected.getDouble(i)
                assertEquals("${case.getString("label")} ${RideFeatures.NAMES[i]}", e, got[i], 1e-6 * maxOf(1.0, kotlin.math.abs(e)))
            }
            assertEquals(case.getDouble("probability"), model.probability(got), 1e-6)
        }
    }

    @Test
    fun steadyDrivingHasNoStops() {
        var lat = 23.75
        val fixes = (0 until 40).map { i ->
            lat += 8.0 * 5 / 111_195
            RideFeatures.WindowFix(i * 5.0, lat, 90.39, 8.0)
        }
        val f = RideFeatures.compute(fixes, emptyList())
        assertEquals(8.0, f[0], 1e-9)
        assertEquals(0.0, f[4], 1e-9) // stops per km
        assertEquals(0.5, f[5], 1e-9) // no stops: no evidence
    }

    @Test
    fun modelFileHasTheExpectedShape() {
        assertTrue(model.votes >= 1)
        assertTrue(model.threshold in 0.0..1.0)
        assertTrue(model.windowS > 0)
    }
}
