package io.github.leox1111111.nfcstart.net

import io.github.leox1111111.nfcstart.data.AppJson
import io.github.leox1111111.nfcstart.model.AgentStatus
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.model.AppList
import io.github.leox1111111.nfcstart.model.AudioOutput
import io.github.leox1111111.nfcstart.model.AudioOutputList
import io.github.leox1111111.nfcstart.model.MusicInfo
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

    suspend fun music(): MusicInfo = AppJson.decodeFromString(MusicInfo.serializer(), call("GET", "/music/playlists"))
}
