package bd.buskothay.app.record

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/** The file format must match what server/buskothay/labelled.py accepts. */
class TripLogTest {

    private fun tempDir(): File = Files.createTempDirectory("trips").toFile()

    @Test
    fun writesMetaFixesStopsAndEnd() {
        val file = File(tempDir(), "t.jsonl")
        val w = TripLogWriter(file, "bus", "A", 1_802_224_800_000, "0.1.0")
        w.fix(1_802_224_805_000, 23.8069, 90.3687, 8f, 6.5f)
        w.fix(1_802_224_810_000, 23.8060, 90.3690, 9f, null)
        w.stop(1_802_224_812_000, 23.8060, 90.3690)
        w.end(1_802_224_815_000)

        val lines = file.readLines().map(::JSONObject)
        assertEquals(listOf("meta", "fix", "fix", "stop", "end"), lines.map { it.getString("type") })
        assertEquals("bus", lines[0].getString("label"))
        assertEquals("A", lines[0].getString("route_id"))
        assertEquals(1_802_224_805_000, lines[1].getLong("ts"))
        assertEquals(6.5, lines[1].getDouble("speed_mps"), 1e-6)
        assertTrue(!lines[2].has("speed_mps"))
        assertEquals(2, w.fixes)
        assertEquals(1, w.stops)
    }

    @Test
    fun busNameIsWritten() {
        val file = File(tempDir(), "t.jsonl")
        TripLogWriter(file, "bus", null, 1_802_224_800_000, "0.1.0", "  Ramjan Paribahan ")
        assertEquals("Ramjan Paribahan", JSONObject(file.readLines().first()).getString("bus_name"))
    }

    @Test
    fun unknownRouteIsJsonNull() {
        val file = File(tempDir(), "t.jsonl")
        TripLogWriter(file, "walk", null, 1_802_224_800_000, "0.1.0")
        val meta = JSONObject(file.readLines().first())
        assertTrue(meta.isNull("route_id"))
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsUnknownLabels() {
        TripLogWriter(File(tempDir(), "t.jsonl"), "plane", null, 0, "0.1.0")
    }

    @Test
    fun fileNameHasLabelAndExtension() {
        val name = TripLogWriter.fileName(1_802_224_800_000, "cng")
        assertTrue(name, Regex("""\d{8}-\d{6}-cng\.jsonl""").matches(name))
    }

    @Test
    fun labelsMatchTheServer() {
        assertEquals(listOf("bus", "rickshaw", "cng", "car", "motorbike", "walk", "other"), TRIP_LABELS)
    }
}
