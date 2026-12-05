package io.github.leox1111111.nfcstart.work

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.core.app.NotificationCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import io.github.leox1111111.nfcstart.R
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.net.AgentClient
import io.github.leox1111111.nfcstart.net.AgentRejected
import io.github.leox1111111.nfcstart.net.WakeOnLan
import java.util.concurrent.TimeUnit

/**
 * Wysyła polecenie uruchomienia setupu. Gdy komputer jest nieosiągalny,
 * WorkManager ponawia próbę (co 10 s, 20 s, 30 s...). Bez stałej usługi.
 */
class RunSetupWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val setupId = inputData.getString(KEY_SETUP_ID) ?: return Result.failure()
        val source = inputData.getString(KEY_SOURCE) ?: "nfc"
        val action = inputData.getString(KEY_ACTION) ?: ACTION_RUN
        val repo = Repository.get(applicationContext)
        val computer = repo.currentComputer()
        if (!computer.isPaired) {
            toast("NFC Start: najpierw sparuj komputer")
            return Result.failure()
        }
        val setup = repo.setup(setupId)
        val name = setup?.name ?: setupId
        val client = AgentClient(computer, timeoutSeconds = 4)

        if (computer.wolEnabled && WakeOnLan.isValidMac(computer.mac)) {
            val awake = runCatching { client.status() }.isSuccess
            if (!awake) {
                runCatching { WakeOnLan.send(computer.mac, computer.host) }
                return retryOrFail(name)
            }
        }

        return try {
            val status = client.command(action, setupId, setup, source)
            val what = if (action == ACTION_STOP) "koniec pracy" else "uruchamiam"
            toast(if (status.loggedIn) "$name: $what" else "$name: $what po zalogowaniu")
            Result.success()
        } catch (e: AgentRejected) {
            toast(
                when (e.code) {
                    401 -> "NFC Start: zły token – sparuj ponownie"
                    404 -> if (action == ACTION_STOP) "NFC Start: agent na komputerze wymaga aktualizacji"
                    else "NFC Start: komputer nie zna setupu „$name”"
                    else -> "NFC Start: ${e.message}"
                },
            )
            Result.failure()
        } catch (e: Exception) {
            retryOrFail(name)
        }
    }

    private fun retryOrFail(name: String): Result =
        if (runAttemptCount + 1 >= MAX_ATTEMPTS) {
            toast("NFC Start: komputer nieosiągalny, nie uruchomiono „$name”")
            Result.failure()
        } else {
            if (runAttemptCount == 0) toast("NFC Start: czekam na komputer…")
            Result.retry()
        }

    private fun toast(text: String) {
        Handler(Looper.getMainLooper()).post {
            Toast.makeText(applicationContext, text, Toast.LENGTH_SHORT).show()
        }
    }

    /** Tylko Android < 12 przy pracy priorytetowej: krótkie powiadomienie na czas wysyłki. */
    override suspend fun getForegroundInfo(): ForegroundInfo {
        val nm = applicationContext.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(
                CHANNEL,
                applicationContext.getString(R.string.channel_sending),
                NotificationManager.IMPORTANCE_MIN,
            ),
        )
        val notification = NotificationCompat.Builder(applicationContext, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("NFC Start")
            .setContentText("Wysyłam polecenie do komputera")
            .setPriority(NotificationCompat.PRIORITY_MIN)
            .build()
        return ForegroundInfo(NOTIFICATION_ID, notification)
    }

    companion object {
        private const val KEY_SETUP_ID = "setup_id"
        private const val KEY_SOURCE = "source"
        private const val KEY_ACTION = "action"
        const val ACTION_RUN = "run"
        const val ACTION_STOP = "stop"
        private const val CHANNEL = "sending"
        private const val NOTIFICATION_ID = 1001
        private const val MAX_ATTEMPTS = 10

        fun enqueue(context: Context, setupId: String, source: String, action: String = ACTION_RUN) {
            val request = OneTimeWorkRequestBuilder<RunSetupWorker>()
                .setInputData(workDataOf(KEY_SETUP_ID to setupId, KEY_SOURCE to source, KEY_ACTION to action))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.LINEAR, 10, TimeUnit.SECONDS)
                .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                .build()
            // Kolejne przyłożenie tego samego chipa zastępuje oczekujące polecenie.
            WorkManager.getInstance(context)
                .enqueueUniqueWork("cmd-$setupId", ExistingWorkPolicy.REPLACE, request)
        }
    }
}
