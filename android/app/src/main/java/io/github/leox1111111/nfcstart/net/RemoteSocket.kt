package io.github.leox1111111.nfcstart.net

import io.github.leox1111111.nfcstart.model.Computer
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit

/** Stałe połączenie z /control/ws dla touchpada i klawiatury (małe opóźnienia). */
class RemoteSocket(private val computer: Computer, private val onState: (Boolean, String?) -> Unit) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .pingInterval(15, TimeUnit.SECONDS)
        .build()

    @Volatile private var ws: WebSocket? = null
    @Volatile private var connecting = false

    fun connect() {
        if (ws != null || connecting) return
        connecting = true
        val url = computer.baseUrl.replaceFirst("http", "ws") + "/control/ws"
        val request = Request.Builder().url(url).header("Authorization", "Bearer ${computer.token}").build()
        http.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                ws = webSocket
                connecting = false
                onState(true, null)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                // Agent odpowiada tylko na błędy, np. brak dostępu do /dev/uinput.
                val msg = Regex("\"message\":\\s*\"([^\"]*)\"").find(text)?.groupValues?.get(1)
                onState(true, msg)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                ws = null
                connecting = false
                onState(false, when (response?.code) {
                    401 -> "zły token – sparuj ponownie"
                    404 -> "zaktualizuj agenta (nfc-start update)"
                    else -> "brak połączenia z komputerem"
                })
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                ws = null
                connecting = false
                onState(false, null)
            }
        })
    }

    fun send(vararg pairs: Pair<String, Any>) {
        val obj = JsonObject(pairs.associate { (k, v) ->
            k to when (v) {
                is Number -> JsonPrimitive(v)
                is Boolean -> JsonPrimitive(v)
                else -> JsonPrimitive(v.toString())
            }
        })
        val socket = ws
        if (socket == null) {
            connect()
            return
        }
        socket.send(obj.toString())
    }

    fun close() {
        ws?.close(1000, "koniec")
        ws = null
        http.dispatcher.executorService.shutdown()
    }
}
