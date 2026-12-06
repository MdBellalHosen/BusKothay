package bd.buskothay.app.service

import bd.buskothay.app.data.Ack
import bd.buskothay.app.data.ApiClient
import bd.buskothay.app.data.Json
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject

/**
 * Sends pings to the server over the /ws/ingest WebSocket, keeps them in a
 * small queue while offline, and falls back to HTTP POST /pings when the
 * WebSocket cannot connect.
 */
class PingSender(private val api: ApiClient, private val scope: CoroutineScope) {

    private val queue = ArrayDeque<JSONObject>()
    @Volatile private var socket: WebSocket? = null
    @Volatile private var connected = false
    @Volatile private var closed = false
    private var flushJob: Job? = null

    private val _lastAck = MutableStateFlow<Ack?>(null)
    val lastAck: StateFlow<Ack?> = _lastAck

    private val _sent = MutableStateFlow(0)
    val sent: StateFlow<Int> = _sent

    fun start() {
        closed = false
        connect()
        flushJob = scope.launch {
            while (isActive) {
                delay(HTTP_FALLBACK_EVERY_MS)
                if (!connected) flushOverHttp()
            }
        }
    }

    @Synchronized
    fun enqueue(ping: JSONObject) {
        queue.addLast(ping)
        while (queue.size > MAX_QUEUE) queue.removeFirst()
        if (connected) flushOverSocket()
    }

    fun stop() {
        closed = true
        flushJob?.cancel()
        socket?.close(1000, null)
        socket = null
        connected = false
    }

    private fun connect() {
        val request = Request.Builder().url(api.webSocketUrl("/ws/ingest")).build()
        socket = api.http.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                connected = true
                flushOverSocket()
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                runCatching { Json.parseAcks(text) }.onSuccess { acks ->
                    acks.lastOrNull()?.let { _lastAck.value = it }
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = reconnectLater()

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = reconnectLater()
        })
    }

    private fun reconnectLater() {
        connected = false
        if (closed) return
        scope.launch {
            delay(ApiClient.RECONNECT_MS)
            if (!closed) connect()
        }
    }

    @Synchronized
    private fun drain(max: Int): List<JSONObject> {
        val out = ArrayList<JSONObject>(minOf(max, queue.size))
        while (out.size < max && queue.isNotEmpty()) out.add(queue.removeFirst())
        return out
    }

    @Synchronized
    private fun requeueFront(items: List<JSONObject>) {
        for (item in items.asReversed()) queue.addFirst(item)
        while (queue.size > MAX_QUEUE) queue.removeLast()
    }

    private fun flushOverSocket() {
        val ws = socket ?: return
        while (true) {
            val batch = drain(BATCH)
            if (batch.isEmpty()) return
            val payload = if (batch.size == 1) batch[0].toString() else JSONArray(batch).toString()
            if (!ws.send(payload)) {
                requeueFront(batch)
                return
            }
            _sent.value += batch.size
        }
    }

    private suspend fun flushOverHttp() {
        val batch = drain(BATCH)
        if (batch.isEmpty()) return
        runCatching { api.postPings(JSONArray(batch).toString()) }
            .onSuccess { acks ->
                _sent.value += batch.size
                acks.lastOrNull()?.let { _lastAck.value = it }
            }
            .onFailure { requeueFront(batch) }
    }

    companion object {
        const val MAX_QUEUE = 240 // 20 minutes of pings at one every 5 s
        const val BATCH = 50
        const val HTTP_FALLBACK_EVERY_MS = 30_000L
    }
}
