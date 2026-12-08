package bd.buskothay.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/** The JSON below is copied from real server responses (see server/tests). */
class JsonTest {

    @Test
    fun parsesRoutes() {
        val routes = Json.parseRoutes(
            """[{"id":"A","name":"Mirpur 10 - Motijheel","name_bn":"মিরপুর ১০ - মতিঝিল","color":"#1E88E5",
               "length_m":11091,"directions":[{"direction":0,"from":"Mirpur 10","to":"Motijheel"},
               {"direction":1,"from":"Motijheel","to":null}]}]""",
        )
        assertEquals(1, routes.size)
        assertEquals("A", routes[0].id)
        assertEquals("Motijheel", routes[0].directions[0].to)
        assertNull(routes[0].directions[1].to)
    }

    @Test
    fun parsesNetwork() {
        val net = Json.parseNetwork(
            """{"routes":[{"id":"ramjan","line":[[23.78,90.36],[23.77,90.42]],"stops":[[23.78,90.36]]}]}""",
        )
        assertEquals("ramjan", net[0].id)
        assertEquals(LatLon(23.78, 90.36), net[0].line[0]) // [lat, lon], unlike GeoJSON
        assertEquals(1, net[0].stops.size)
    }

    @Test
    fun searchFindsBusesByCompanyAliasAndBangla() {
        val routes = Json.parseRoutes(
            """[{"id":"ramjan","name":"Gabtoli - Demra","color":"#000","directions":[],
               "operators":[{"name":"Ramjan","name_bn":"রমযান বাস"}],"aliases":["Romjan","রমজান"]},
               {"id":"bikash","name":"Azimpur - Kamarpara","color":"#000","directions":[],"operators":["Bikash"]}]""",
        )
        assertEquals(listOf("ramjan"), bd.buskothay.app.ui.filterRoutes(routes, "romjan").map { it.id })
        assertEquals(listOf("ramjan"), bd.buskothay.app.ui.filterRoutes(routes, "রমজান").map { it.id })
        assertEquals(listOf("bikash"), bd.buskothay.app.ui.filterRoutes(routes, "BIK").map { it.id })
        assertEquals(2, bd.buskothay.app.ui.filterRoutes(routes, " ").size)
    }

    @Test
    fun parsesBusCompanies() {
        val routes = Json.parseRoutes(
            """[{"id":"ramjan","name":"Abdullahpur - Gulistan","name_bn":"","color":"#546E7A","length_m":17807,
               "operators":[{"name":"Ramjan Paribahan","name_bn":"রমজান পরিবহন"},"Second Co",{"name":""}],
               "aliases":["Romjan"],"snapped":false,"directions":[]},
               {"id":"A","name":"Old","color":"#1E88E5","directions":[]}]""",
        )
        assertEquals(listOf(Operator("Ramjan Paribahan", "রমজান পরিবহন"), Operator("Second Co")), routes[0].operators)
        assertTrue(routes[1].operators.isEmpty())
    }

    @Test
    fun parsesRouteDetail() {
        val d = Json.parseRouteDetail(
            """{"id":"B","name":"Mohammadpur - Gulistan","name_bn":"","color":"#43A047","length_m":7254,
               "directions":[],"note":"",
               "geometry":{"type":"LineString","coordinates":[[90.3628,23.7586],[90.3735,23.76]]},
               "stops":{"0":[{"id":"mohammadpur","name":"Mohammadpur","name_bn":"মোহাম্মদপুর","lat":23.7586,"lon":90.3628,"s_m":0,"index":0}],
                        "1":[]}}""",
        )
        assertEquals(2, d.line.size)
        assertEquals(23.7586, d.line[0].lat, 1e-9)
        assertEquals(90.3628, d.line[0].lon, 1e-9)
        assertEquals("mohammadpur", d.stops[0]!![0].id)
        assertTrue(d.stops[1]!!.isEmpty())
    }

    @Test
    fun parsesSnapshotAndArrivals() {
        val s = Json.parseSnapshot(
            """{"type":"buses","route_id":"A","ts":1802224800.0,"buses":[{"id":"A-0-0001","route_id":"A",
               "direction":0,"lat":23.79,"lon":90.37,"s_m":1500.0,"speed_kmh":21.6,"riders":2,"confirmed":true,
               "age_s":3.0,"next_stop_id":"kazipara","next_stop_eta_s":95}]}""",
        )
        assertEquals(1, s.buses.size)
        assertEquals(95, s.buses[0].nextStopEtaS)
        assertTrue(s.buses[0].confirmed)

        val a = Json.parseArrivals(
            """{"stop":{"id":"farmgate","name":"Farmgate","name_bn":""},"arrivals":[{"route_id":"C",
               "direction":0,"bus_id":"C-0-0003","eta_s":240,"distance_m":1300,"confirmed":false,"age_s":4.0}]}""",
        )
        assertEquals(240, a[0].etaS)
        assertFalse(a[0].confirmed)
    }

    @Test
    fun parsesAcksSingleAndBatch() {
        val one = Json.parseAcks("""{"ok":true,"on_route":true,"route_id":"A","direction":1,"confirmed":true}""")
        assertEquals("A", one.single().routeId)
        assertEquals(1, one.single().direction)
        val many = Json.parseAcks("""[{"ok":false,"reason":"jump"},{"ok":true,"on_route":false}]""")
        assertEquals("jump", many[0].reason)
        assertNull(many[1].routeId)
    }

    @Test
    fun normalizesServerUrl() {
        assertEquals("http://192.168.0.5:8000", AppSettings.normalizeUrl(" 192.168.0.5:8000/ "))
        assertEquals("https://bus.example.org", AppSettings.normalizeUrl("https://bus.example.org/"))
    }

    @Test
    fun localDateFormatIsStable() {
        // the daily device ID is keyed by this string
        assertEquals("2027-02-10", LocalDate.of(2027, 2, 10).toString())
    }
}
