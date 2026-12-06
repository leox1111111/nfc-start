package io.github.leox1111111.nfcstart.files

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.model.Computer
import io.github.leox1111111.nfcstart.model.OutboxFile
import io.github.leox1111111.nfcstart.net.AgentClient
import io.github.leox1111111.nfcstart.net.AgentRejected
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.io.OutputStream
import java.util.concurrent.TimeUnit

/**
 * Pobiera pliki, które komputer przygotował dla telefonu ("Wyślij na telefon"),
 * do folderu Pobrane/NFC Start. Działa po otwarciu aplikacji i co 15 minut w tle.
 */
class DownloadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    private val http = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .build()

    override suspend fun doWork(): Result {
        val computer = Repository.get(applicationContext).currentComputer()
        if (!computer.isPaired) return Result.success()
        val client = AgentClient(computer, timeoutSeconds = 4)
        val files = try {
            client.outbox()
        } catch (e: AgentRejected) {
            return Result.success() // stary agent albo zły token – nic do pobrania
        } catch (e: IOException) {
            return Result.success() // komputer poza zasięgiem – spróbujemy przy następnym razie
        }
        var received = 0
        for (f in files) {
            val uri = runCatching { download(computer, f) }.getOrNull() ?: continue
            runCatching { client.deleteOutbox(f.id) }
            received++
            notifyReceived(f.name, uri)
        }
        return Result.success()
    }

    private suspend fun download(computer: Computer, f: OutboxFile): Uri = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url("${computer.baseUrl}/outbox/${f.id}")
            .header("Authorization", "Bearer ${computer.token}")
            .build()
        http.newCall(request).execute().use { resp ->
            if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}")
            val body = resp.body ?: throw IOException("pusta odpowiedź")
            val (uri, out) = openTarget(FileSender.cleanName(f.name))
            try {
                out.use { body.byteStream().copyTo(it, 256 * 1024) }
            } catch (e: Exception) {
                if (uri.scheme == "content") applicationContext.contentResolver.delete(uri, null, null)
                throw e
            }
            if (Build.VERSION.SDK_INT >= 29 && uri.scheme == "content") {
                applicationContext.contentResolver.update(
                    uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null,
                )
            }
            uri
        }
    }

    /** Android 10+: MediaStore (bez uprawnień). Starsze: folder aplikacji w Pobranych. */
    private fun openTarget(name: String): Pair<Uri, OutputStream> {
        val ctx = applicationContext
        if (Build.VERSION.SDK_INT >= 29) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, mimeOf(name))
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/NFC Start")
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val uri = ctx.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("nie można utworzyć pliku")
            val out = ctx.contentResolver.openOutputStream(uri) ?: throw IOException("nie można zapisać")
            return uri to out
        }
        val dir = File(ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "NFC Start").apply { mkdirs() }
        var target = File(dir, name)
        var i = 1
        while (target.exists()) target = File(dir, "${target.nameWithoutExtension.substringBefore(" (")} (${i++}).${target.extension}")
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.files", target)
        return uri to target.outputStream()
    }

    private fun mimeOf(name: String): String =
        MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase())
            ?: "application/octet-stream"

    private fun notifyReceived(name: String, uri: Uri) {
        val ctx = applicationContext
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(ctx, android.Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Pliki z komputera", NotificationManager.IMPORTANCE_DEFAULT))
        val open = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mimeOf(name))
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        val pi = PendingIntent.getActivity(ctx, name.hashCode(), open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle("Odebrano z komputera")
            .setContentText("$name – Pobrane/NFC Start")
            .setContentIntent(pi)
            .setAutoCancel(true)
            .build()
        nm.notify(3000 + (name.hashCode() and 0xFFF), n)
    }

    companion object {
        private const val CHANNEL = "download"

        private val constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.UNMETERED).build()

        /** Teraz (np. po otwarciu aplikacji). */
        fun checkNow(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                "outbox-now", ExistingWorkPolicy.KEEP,
                OneTimeWorkRequestBuilder<DownloadWorker>()
                    .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                    .build(),
            )
        }

        /** Co 15 minut w tle, tylko przez Wi-Fi. */
        fun schedule(context: Context) {
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                "outbox-periodic", ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<DownloadWorker>(15, TimeUnit.MINUTES).setConstraints(constraints).build(),
            )
        }
    }
}
