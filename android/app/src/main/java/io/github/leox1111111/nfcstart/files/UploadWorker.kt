package io.github.leox1111111.nfcstart.files

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.net.AgentRejected
import io.github.leox1111111.nfcstart.net.FileUploader
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit

/** Wysyła przygotowane pliki na komputer, z paskiem postępu w powiadomieniu i ponawianiem. */
class UploadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    private val notificationId = 2000 + (id.hashCode() and 0xFFF)

    override suspend fun doWork(): Result {
        val paths = inputData.getStringArray(KEY_FILES)?.toList().orEmpty()
        // Pliki już wysłane przy poprzedniej próbie są usunięte – zostają tylko pozostałe.
        val files = paths.map(::File).filter { it.exists() }
        if (files.isEmpty()) return Result.success()
        val computer = Repository.get(applicationContext).currentComputer()
        if (!computer.isPaired) {
            toast("NFC Start: najpierw sparuj komputer")
            cleanup(paths)
            return Result.failure()
        }
        val total = paths.size
        val doneBefore = total - files.size
        val uploader = FileUploader(computer)
        try {
            files.forEachIndexed { i, file ->
                val label = "${doneBefore + i + 1}/$total: ${file.name}"
                // Android 12+ nie pozwala startować usługi pierwszoplanowej z tła (np. przy ponowieniu) –
                // wtedy wysyłamy bez powiadomienia z postępem.
                runCatching { setForeground(foregroundInfo(label, 0)) }
                var lastPercent = -1
                uploader.upload(file, file.name) { sent, size ->
                    val percent = if (size > 0) (sent * 100 / size).toInt() else 0
                    if (percent != lastPercent && percent % 5 == 0) {
                        lastPercent = percent
                        runCatching { setForegroundAsync(foregroundInfo(label, percent)) }
                    }
                }
                file.delete()
            }
        } catch (e: AgentRejected) {
            toast(
                when (e.code) {
                    401 -> "NFC Start: zły token – sparuj ponownie"
                    404 -> "NFC Start: zaktualizuj agenta na komputerze (nfc-start update)"
                    413 -> "NFC Start: plik za duży"
                    else -> "NFC Start: ${e.message}"
                },
            )
            cleanup(paths)
            return Result.failure()
        } catch (e: Exception) {
            return if (runAttemptCount + 1 >= MAX_ATTEMPTS) {
                toast("NFC Start: komputer nieosiągalny, nie wysłano plików")
                cleanup(paths)
                Result.failure()
            } else {
                if (runAttemptCount == 0) toast("NFC Start: czekam na komputer…")
                Result.retry()
            }
        }
        cleanup(paths)
        toast(if (total == 1) "Wysłano na komputer: ${File(paths[0]).name}" else "Wysłano na komputer: $total pliki")
        return Result.success()
    }

    private fun cleanup(paths: List<String>) {
        paths.firstOrNull()?.let { File(it).parentFile?.parentFile?.deleteRecursively() }
    }

    private fun toast(text: String) {
        Handler(Looper.getMainLooper()).post {
            Toast.makeText(applicationContext, text, Toast.LENGTH_LONG).show()
        }
    }

    private fun foregroundInfo(text: String, percent: Int): ForegroundInfo {
        val nm = applicationContext.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL, "Wysyłanie plików", NotificationManager.IMPORTANCE_LOW),
        )
        val notification = NotificationCompat.Builder(applicationContext, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("Wysyłam na komputer")
            .setContentText(text)
            .setProgress(100, percent, percent == 0)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
        return if (Build.VERSION.SDK_INT >= 29) {
            ForegroundInfo(notificationId, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            ForegroundInfo(notificationId, notification)
        }
    }

    override suspend fun getForegroundInfo(): ForegroundInfo = foregroundInfo("Przygotowuję…", 0)

    companion object {
        private const val KEY_FILES = "files"
        private const val CHANNEL = "upload"
        private const val MAX_ATTEMPTS = 10

        fun enqueue(context: Context, paths: List<String>) {
            val request = OneTimeWorkRequestBuilder<UploadWorker>()
                .setInputData(workDataOf(KEY_FILES to paths.toTypedArray()))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.LINEAR, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "upload-${UUID.randomUUID()}",
                androidx.work.ExistingWorkPolicy.KEEP,
                request,
            )
        }
    }
}
