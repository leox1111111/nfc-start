package io.github.leox1111111.nfcstart.child

import io.github.leox1111111.nfcstart.data.AppJson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.net.URLDecoder
import java.util.concurrent.TimeUnit

/** Laptop z trybem dziecka (sparowany kodem z `sudo child-mode pair`). */
data class ChildComputer(
    val host: String = "",
    val port: Int = 8766,
    val token: String = "",
    val name: String = "",
    val user: String = "",
) {
    val isPaired get() = host.isNotBlank() && token.isNotBlank()
    val baseUrl get() = "http://$host:$port"

    companion object {
        /** nfcstart://child?h=IP&p=8766&t=TOKEN&n=NAZWA&u=KONTO */
        fun parse(text: String?): ChildComputer? {
            val t = text?.trim() ?: return null
            val prefix = "nfcstart://child?"
            if (!t.startsWith(prefix)) return null
            val q = t.removePrefix(prefix).split('&').mapNotNull {
                val i = it.indexOf('=')
                if (i <= 0) null else URLDecoder.decode(it.substring(0, i), "UTF-8") to URLDecoder.decode(it.substring(i + 1), "UTF-8")
            }.toMap()
            val port = q["p"]?.toIntOrNull() ?: return null
            if (q["h"].isNullOrBlank() || q["t"].isNullOrBlank()) return null
            return ChildComputer(q["h"]!!, port, q["t"]!!, q["n"].orEmpty(), q["u"].orEmpty())
        }
    }
}

@Serializable
data class ChildApp(
    val name: String,
    val rule: String = "",
    @SerialName("allowed_now") val allowedNow: Boolean = true,
    val found: Boolean = true,
)

@Serializable
data class ChildStatus(
    val version: String = "",
    val user: String = "",
    @SerialName("logged_in") val loggedIn: Boolean = false,
    val active: Boolean = false,
    @SerialName("used_today") val usedToday: Int = 0,
    @SerialName("daily_limit") val dailyLimit: Int = 0,
    @SerialName("bonus_today") val bonusToday: Int = 0,
    val remaining: Int? = null,
    @SerialName("in_hours") val inHours: Boolean = true,
    val paused: Boolean = false,
    @SerialName("block_until") val blockUntil: Double? = null,
    val apps: List<ChildApp> = emptyList(),
    val week: List<Int> = emptyList(),
)

@Serializable
data class ChildConfig(
    val user: String = "",
    @SerialName("daily_limit") val dailyLimit: Int = 0,
    /** dni ("pn-pt", "sob", "nd") -> "08:00-20:00"; pusta wartość = ten dzień bez komputera; pusta mapa = bez ograniczeń */
    val hours: Map<String, String> = emptyMap(),
    /** aplikacja -> "zawsze" | "nigdy" | "pn-pt 15:00-17:00; nd 10:00-12:00" */
    val apps: Map<String, String> = emptyMap(),
    @SerialName("family_filter") val familyFilter: Boolean = true,
    @SerialName("blocked_sites") val blockedSites: List<String> = emptyList(),
)

class ChildRejected(val code: Int, message: String) : Exception(message)

class ChildClient(private val c: ChildComputer) {
    private val http = OkHttpClient.Builder().connectTimeout(5, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    private val json = "application/json; charset=utf-8".toMediaType()

    private suspend fun call(method: String, path: String, body: String? = null): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(c.baseUrl + path).header("Authorization", "Bearer ${c.token}")
            .method(method, body?.toRequestBody(json))
            .build()
        http.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (resp.isSuccessful) return@use text
            val msg = runCatching { AppJson.parseToJsonElement(text).jsonObject["error"]?.jsonPrimitive?.content }
                .getOrNull() ?: "HTTP ${resp.code}"
            if (resp.code in 400..499) throw ChildRejected(resp.code, msg) else throw IOException(msg)
        }
    }

    private fun obj(vararg pairs: Pair<String, Any>) = JsonObject(pairs.associate { (k, v) ->
        k to when (v) { is Number -> JsonPrimitive(v); is Boolean -> JsonPrimitive(v); else -> JsonPrimitive(v.toString()) }
    }).toString()

    suspend fun status() = AppJson.decodeFromString(ChildStatus.serializer(), call("GET", "/status"))
    suspend fun config() = AppJson.decodeFromString(ChildConfig.serializer(), call("GET", "/config"))
    suspend fun saveConfig(cfg: ChildConfig) =
        AppJson.decodeFromString(ChildConfig.serializer(), call("PUT", "/config", AppJson.encodeToString(ChildConfig.serializer(), cfg)))
    suspend fun bonus(minutes: Int) { call("POST", "/bonus", obj("minutes" to minutes)) }
    suspend fun blockUntil(hhmm: String) { call("POST", "/block", obj("until" to hhmm)) }
    suspend fun blockFor(minutes: Int) { call("POST", "/block", obj("minutes" to minutes)) }
    suspend fun unblock() { call("POST", "/block", obj("clear" to true)) }
    suspend fun pause(paused: Boolean) { call("POST", "/pause", obj("paused" to paused)) }
    suspend fun logout() { call("POST", "/logout", "{}") }
}
