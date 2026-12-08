package bd.buskothay.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Talks to the BusKothay server. The base URL is read on every call, so settings changes apply at once. */
class ApiClient(
    private val baseUrl: () -> String,
    val http: OkHttpClient = defaultHttpClient,
    private val cache: ResponseCache? = null,
) {

    /** True when the last route or stop answer came from the phone's copy (no internet). */
    @Volatile
    var offline: Boolean = false
        private set

    suspend fun routes(): List<RouteSummary> = Json.parseRoutes(get("/routes"))

    suspend fun route(id: String): RouteDetail = Json.parseRouteDetail(get("/routes/$id"))

    /** Every route's line and stops in one request (ride detection needs them all). */
    suspend fun network(): List<NetworkRoute> = Json.parseNetwork(get("/network"))

    suspend fun stopArrivals(stopId: String): List<Arrival> = Json.parseArrivals(get("/stops/$stopId/eta"))

    suspend fun postPings(jsonArray: String): List<Ack> = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(baseUrl() + "/pings")
            .post(jsonArray.toRequestBody(JSON))
            .build()
        http.newCall(request).execute().use { response -> Json.parseAcks(response.bodyOrThrow()) }
    }

    /** Uploads a labelled trip file (JSON Lines); returns the server's trip ID. */
    suspend fun uploadLabelledTrip(text: String): String = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(baseUrl() + "/labelled-trips")
            .post(text.toRequestBody(NDJSON))
            .build()
        http.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}: $body")
            org.json.JSONObject(body).getString("id")
        }
    }

    fun webSocketUrl(path: String): String {
        val base = baseUrl()
        return when {
            base.startsWith("https://") -> "wss://" + base.removePrefix("https://") + path
            base.startsWith("http://") -> "ws://" + base.removePrefix("http://") + path
            else -> base + path
        }
    }

    /** Live buses on a route; reconnects by itself until the collector stops. */
    fun liveRoute(routeId: String): Flow<RouteSnapshot> = callbackFlow {
        var socket: WebSocket? = null
        var closed = false

        fun connect() {
            val request = Request.Builder().url(webSocketUrl("/ws/routes/$routeId")).build()
            socket = http.newWebSocket(request, object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) {
                    runCatching { Json.parseSnapshot(text) }.onSuccess { trySend(it) }
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    if (!closed) launch { delay(RECONNECT_MS); connect() }
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    if (!closed) launch { delay(RECONNECT_MS); connect() }
                }
            })
        }

        connect()
        awaitClose {
            closed = true
            socket?.close(1000, null)
        }
    }

    private suspend fun get(path: String): String = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(baseUrl() + path).build()
        val useCache = cache != null && ResponseCache.cacheable(path)
        try {
            val body = http.newCall(request).execute().use { it.bodyOrThrow() }
            if (useCache) {
                cache!!.put(path, body)
                offline = false
            }
            body
        } catch (e: IOException) {
            val saved = if (useCache) cache!!.get(path) else null
            if (saved == null) throw e
            offline = true
            saved
        }
    }

    private fun Response.bodyOrThrow(): String {
        if (!isSuccessful) throw IOException("HTTP $code from ${request.url}")
        return body?.string() ?: throw IOException("empty response from ${request.url}")
    }

    companion object {
        private val JSON = "application/json".toMediaType()
        private val NDJSON = "application/x-ndjson".toMediaType()
        const val RECONNECT_MS = 3_000L

        val defaultHttpClient: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS)
            .build()
    }
}
