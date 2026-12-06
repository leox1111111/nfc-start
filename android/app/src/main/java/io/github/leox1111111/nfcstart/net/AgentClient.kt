package io.github.leox1111111.nfcstart.net

import io.github.leox1111111.nfcstart.data.AppJson
import io.github.leox1111111.nfcstart.model.AgentStatus
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.model.AppList
import io.github.leox1111111.nfcstart.model.AudioOutput
import io.github.leox1111111.nfcstart.model.AudioOutputList
import io.github.leox1111111.nfcstart.model.ControlResult
import io.github.leox1111111.nfcstart.model.HistoryEntry
import io.github.leox1111111.nfcstart.model.HistoryList
import io.github.leox1111111.nfcstart.model.MusicInfo
import io.github.leox1111111.nfcstart.model.OutboxFile
import io.github.leox1111111.nfcstart.model.OutboxList
import kotlinx.serialization.json.JsonObject
import io.github.leox1111111.nfcstart.model.Computer
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.model.SetupList
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Błąd, którego nie warto ponawiać (zły token, brak setupu, zły format). */
class AgentRejected(val code: Int, message: String) : Exception(message)

@Serializable
private data class RunBody(val source: String, val setup: Setup?)

class AgentClient(private val computer: Computer, timeoutSeconds: Long = 6) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(timeoutSeconds, TimeUnit.SECONDS)
        .readTimeout(timeoutSeconds * 2, TimeUnit.SECONDS)
        .callTimeout(timeoutSeconds * 3, TimeUnit.SECONDS)
        .build()

    private val jsonType = "application/json; charset=utf-8".toMediaType()

    private suspend fun call(method: String, path: String, body: String? = null): String =
        withContext(Dispatchers.IO) {
            val reqBody: RequestBody? = body?.toRequestBody(jsonType)
            val request = Request.Builder()
                .url(computer.baseUrl + path)
                .header("Authorization", "Bearer ${computer.token}")
                .method(method, reqBody ?: if (method == "POST" || method == "PUT") "".toRequestBody(null) else null)
                .build()
            http.newCall(request).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                when {
                    resp.isSuccessful -> text
                    resp.code in 400..499 && resp.code != 429 -> {
                        val msg = runCatching {
                            AppJson.parseToJsonElement(text).let { el ->
                                (el as? kotlinx.serialization.json.JsonObject)?.get("error")?.toString()?.trim('"')
                            }
                        }.getOrNull() ?: "HTTP ${resp.code}"
                        throw AgentRejected(resp.code, msg)
                    }
                    else -> throw IOException("HTTP ${resp.code}")
                }
            }
        }

    suspend fun status(): AgentStatus = AppJson.decodeFromString(AgentStatus.serializer(), call("GET", "/status"))

    suspend fun apps(): List<AppInfo> = AppJson.decodeFromString(AppList.serializer(), call("GET", "/apps")).apps

    suspend fun getSetups(): SetupList = AppJson.decodeFromString(SetupList.serializer(), call("GET", "/setups"))

    suspend fun putSetups(setups: List<Setup>) {
        call("PUT", "/setups", AppJson.encodeToString(SetupList.serializer(), SetupList(setups = setups)))
    }

    /** action: "run" (uruchom) albo "stop" (koniec pracy). */
    suspend fun command(action: String, setupId: String, setup: Setup?, source: String): AgentStatus {
        val body = AppJson.encodeToString(RunBody.serializer(), RunBody(source, setup))
        val path = if (action == "stop") "/stop/$setupId" else "/run/$setupId"
        return AppJson.decodeFromString(AgentStatus.serializer(), call("POST", path, body))
    }

    suspend fun audioOutputs(): List<AudioOutput> =
        AppJson.decodeFromString(AudioOutputList.serializer(), call("GET", "/audio-outputs")).outputs

    suspend fun history(limit: Int = 100): List<HistoryEntry> =
        AppJson.decodeFromString(HistoryList.serializer(), call("GET", "/history?limit=$limit")).history

    suspend fun outbox(): List<OutboxFile> =
        AppJson.decodeFromString(OutboxList.serializer(), call("GET", "/outbox")).files

    suspend fun deleteOutbox(id: String) {
        call("DELETE", "/outbox/$id")
    }

    /** Polecenie pilota, np. {"t":"media","c":"next"}. Błąd zwraca agent w polu message. */
    suspend fun control(msg: JsonObject): ControlResult = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(computer.baseUrl + "/control")
            .header("Authorization", "Bearer ${computer.token}")
            .post(msg.toString().toRequestBody(jsonType))
            .build()
        http.newCall(request).execute().use { resp ->
            if (resp.code == 401) throw AgentRejected(401, "zły token")
            if (resp.code == 404) throw AgentRejected(404, "agent wymaga aktualizacji")
            runCatching { AppJson.decodeFromString(ControlResult.serializer(), resp.body?.string().orEmpty()) }
                .getOrDefault(ControlResult(resp.isSuccessful, "HTTP ${resp.code}"))
        }
    }

    /** Zrzut ekranu jako PNG. */
    suspend fun screenshot(): ByteArray = withContext(Dispatchers.IO) {
        val slow = http.newBuilder().readTimeout(30, TimeUnit.SECONDS).callTimeout(40, TimeUnit.SECONDS).build()
        val request = Request.Builder()
            .url(computer.baseUrl + "/screenshot")
            .header("Authorization", "Bearer ${computer.token}")
            .build()
        slow.newCall(request).execute().use { resp ->
            val body = resp.body?.bytes() ?: ByteArray(0)
            if (!resp.isSuccessful) {
                val msg = runCatching {
                    (AppJson.parseToJsonElement(String(body)) as? JsonObject)?.get("error")?.toString()?.trim('"')
                }.getOrNull() ?: "HTTP ${resp.code}"
                throw AgentRejected(resp.code, msg)
            }
            body
        }
    }

    suspend fun music(): MusicInfo = AppJson.decodeFromString(MusicInfo.serializer(), call("GET", "/music/playlists"))
}
