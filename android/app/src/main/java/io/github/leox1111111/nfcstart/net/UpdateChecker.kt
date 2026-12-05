package io.github.leox1111111.nfcstart.net

import io.github.leox1111111.nfcstart.data.AppJson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

@Serializable
private data class GhAsset(val name: String, @SerialName("browser_download_url") val url: String)

@Serializable
private data class GhRelease(
    @SerialName("tag_name") val tag: String,
    @SerialName("html_url") val page: String = "",
    val assets: List<GhAsset> = emptyList(),
)

data class UpdateInfo(val version: String, val apkUrl: String, val pageUrl: String)

/** Sprawdza najnowszy Release na GitHubie. */
object UpdateChecker {
    private const val LATEST = "https://api.github.com/repos/leox1111111/nfc-start/releases/latest"

    private val http = OkHttpClient.Builder().callTimeout(15, TimeUnit.SECONDS).build()

    /** "v0.10.1" -> [0, 10, 1]; porównanie liczbowe, nie tekstowe. */
    fun parse(version: String): List<Int> =
        version.trim().removePrefix("v").split('.', '-').mapNotNull { it.toIntOrNull() }

    fun isNewer(candidate: String, current: String): Boolean {
        val a = parse(candidate)
        val b = parse(current)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }
            val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    /** null = brak nowszej wersji. Wyjątek = brak sieci / błąd GitHuba. */
    suspend fun check(currentVersion: String): UpdateInfo? = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(LATEST).header("Accept", "application/vnd.github+json").build()
        val text = http.newCall(request).execute().use { resp ->
            if (!resp.isSuccessful) error("GitHub: HTTP ${resp.code}")
            resp.body?.string().orEmpty()
        }
        val release = AppJson.decodeFromString(GhRelease.serializer(), text)
        if (!isNewer(release.tag, currentVersion)) return@withContext null
        val apk = release.assets.firstOrNull { it.name.endsWith(".apk") } ?: return@withContext null
        UpdateInfo(release.tag, apk.url, release.page)
    }
}
