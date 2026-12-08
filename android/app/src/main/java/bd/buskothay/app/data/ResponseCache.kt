package bd.buskothay.app.data

import java.io.File

/**
 * Keeps the last good answer for route and stop requests on the phone, so the
 * route list, route lines and stops still open with no internet.
 */
class ResponseCache(private val dir: File) {

    fun put(path: String, body: String) {
        runCatching {
            dir.mkdirs()
            val tmp = File(dir, fileName(path) + ".tmp")
            tmp.writeText(body)
            tmp.renameTo(File(dir, fileName(path)))
        }
    }

    fun get(path: String): String? = runCatching {
        File(dir, fileName(path)).takeIf { it.isFile }?.readText()
    }.getOrNull()

    companion object {
        /** Only route and stop data is cached; live buses and arrivals never are. */
        fun cacheable(path: String): Boolean =
            path == "/routes" || path == "/network" ||
                (path.startsWith("/routes/") && path.count { it == '/' } == 2)

        fun fileName(path: String): String =
            path.trim('/').ifEmpty { "root" }.replace(Regex("[^A-Za-z0-9_-]"), "_") + ".json"
    }
}
