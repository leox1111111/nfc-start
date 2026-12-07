package io.github.leox1111111.nfcstart.auto

import android.Manifest
import android.app.PendingIntent
import android.bluetooth.BluetoothClass
import android.bluetooth.BluetoothDevice
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.net.AgentClient
import io.github.leox1111111.nfcstart.work.RunSetupWorker
import kotlinx.coroutines.flow.first
import java.util.concurrent.TimeUnit

/** Słuchawki Bluetooth połączone -> setup (np. "Muzyka"). */
class BluetoothTriggerReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != BluetoothDevice.ACTION_ACL_CONNECTED) return
        if (Build.VERSION.SDK_INT >= 31 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED
        ) return
        @Suppress("DEPRECATION")
        val device: BluetoothDevice? = if (Build.VERSION.SDK_INT >= 33) {
            intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE, BluetoothDevice::class.java)
        } else {
            intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE)
        }
        val major = runCatching { device?.bluetoothClass?.majorDeviceClass }.getOrNull()
        if (major != BluetoothClass.Device.Major.AUDIO_VIDEO) return
        TriggerWorker.enqueue(context, TriggerWorker.BT)
    }
}

/** Telefon połączył się z siecią -> jeśli to sieć z komputerem, setup "po powrocie do domu". */
class NetworkTriggerReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        TriggerWorker.enqueue(context, TriggerWorker.HOME)
    }
}

class TriggerWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val kind = inputData.getString(KEY) ?: return Result.success()
        val repo = Repository.get(applicationContext)
        val (bt, home) = repo.triggers.first()
        val setupId = (if (kind == BT) bt else home) ?: return Result.success()
        val computer = repo.currentComputer()
        if (!computer.isPaired) return Result.success()
        // "Dom" = komputer odpowiada w tej sieci. Bez sprawdzania nazwy Wi-Fi (nie trzeba lokalizacji).
        val reachable = runCatching { AgentClient(computer, timeoutSeconds = 3).status() }.isSuccess
        if (!reachable) return Result.success()
        val cooldown = if (kind == HOME) 4 * 3600_000L else 10 * 60_000L
        if (!repo.tryCooldown(kind == HOME, cooldown)) return Result.success()
        RunSetupWorker.enqueue(applicationContext, setupId, if (kind == HOME) "home" else "bluetooth")
        return Result.success()
    }

    companion object {
        const val BT = "bt"
        const val HOME = "home"
        private const val KEY = "kind"

        fun enqueue(context: Context, kind: String) {
            val req = OneTimeWorkRequestBuilder<TriggerWorker>()
                .setInputData(workDataOf(KEY to kind))
                .setInitialDelay(if (kind == HOME) 5 else 2, TimeUnit.SECONDS)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork("trigger-$kind", ExistingWorkPolicy.REPLACE, req)
        }

        /** Rejestruje nasłuch połączenia z Wi-Fi (działa też, gdy aplikacja jest zamknięta). */
        fun registerHomeNetwork(context: Context, enabled: Boolean) {
            val cm = context.getSystemService(ConnectivityManager::class.java)
            val pi = PendingIntent.getBroadcast(
                context, 77, Intent(context, NetworkTriggerReceiver::class.java),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE,
            )
            runCatching { cm.unregisterNetworkCallback(pi) }
            if (enabled) {
                val req = NetworkRequest.Builder()
                    .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build()
                runCatching { cm.registerNetworkCallback(req, pi) }
            }
        }
    }
}
