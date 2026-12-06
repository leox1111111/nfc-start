package io.github.leox1111111.nfcstart.files

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

/**
 * Przygotowuje pliki do wysłania: kopiuje je do pamięci podręcznej aplikacji
 * (dostęp do pliku z innej aplikacji wygasa po zamknięciu okna udostępniania),
 * a potem zleca wysyłkę w tle [UploadWorker].
 */
object FileSender {

    fun displayName(context: Context, uri: Uri): String {
        runCatching {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0) c.getString(idx)?.takeIf { it.isNotBlank() }?.let { return it }
                }
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() } ?: "plik"
    }

    /** Usuwa z nazwy znaki niedozwolone w nazwie pliku (komputer i tak ją sprawdza). */
    fun cleanName(name: String): String =
        name.substringAfterLast('/').replace(Regex("[\\\\:*?\"<>|\\x00-\\x1f]"), "_").trim().ifBlank { "plik" }

    /** Kopiuje pliki i zleca wysyłkę. onProgress(skopiowane, wszystkie). Zwraca liczbę plików. */
    suspend fun stageAndSend(
        context: Context,
        uris: List<Uri>,
        onProgress: (Int, Int) -> Unit = { _, _ -> },
    ): Int = withContext(Dispatchers.IO) {
        val batch = File(context.cacheDir, "upload/${UUID.randomUUID()}").apply { mkdirs() }
        val staged = mutableListOf<String>()
        uris.forEachIndexed { i, uri ->
            val name = cleanName(displayName(context, uri))
            // Osobny podfolder na plik: dwa pliki o tej samej nazwie się nie nadpiszą.
            val dir = File(batch, i.toString()).apply { mkdirs() }
            val target = File(dir, name)
            context.contentResolver.openInputStream(uri)?.use { input ->
                target.outputStream().use { input.copyTo(it, 256 * 1024) }
                staged += target.absolutePath
            }
            withContext(Dispatchers.Main) { onProgress(i + 1, uris.size) }
        }
        if (staged.isNotEmpty()) UploadWorker.enqueue(context, staged)
        staged.size
    }
}
