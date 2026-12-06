package io.github.leox1111111.nfcstart.net

import io.github.leox1111111.nfcstart.model.Computer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

/** Wysyła plik na komputer: POST /upload?name=..., treść = bajty pliku. */
class FileUploader(private val computer: Computer) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .callTimeout(0, TimeUnit.SECONDS) // duże pliki: bez limitu całkowitego czasu
        .build()

    private class ProgressBody(
        private val file: File,
        private val onProgress: (Long, Long) -> Unit,
    ) : RequestBody() {
        override fun contentType(): MediaType = "application/octet-stream".toMediaType()
        override fun contentLength(): Long = file.length()
        override fun writeTo(sink: BufferedSink) {
            val size = file.length()
            var sent = 0L
            val buffer = ByteArray(256 * 1024)
            file.inputStream().use { input ->
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    sink.write(buffer, 0, n)
                    sent += n
                    onProgress(sent, size)
                }
            }
        }
    }

    companion object {
        fun encodeName(name: String): String = URLEncoder.encode(name, "UTF-8").replace("+", "%20")
    }

    suspend fun upload(file: File, name: String, onProgress: (Long, Long) -> Unit) = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url("${computer.baseUrl}/upload?name=${encodeName(name)}")
            .header("Authorization", "Bearer ${computer.token}")
            .post(ProgressBody(file, onProgress))
            .build()
        http.newCall(request).execute().use { resp ->
            when {
                resp.isSuccessful -> Unit
                resp.code in 400..499 && resp.code != 429 -> throw AgentRejected(resp.code, "HTTP ${resp.code}")
                else -> throw IOException("HTTP ${resp.code}")
            }
        }
    }
}
