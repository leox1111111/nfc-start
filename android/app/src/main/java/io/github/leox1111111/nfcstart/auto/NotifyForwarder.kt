package io.github.leox1111111.nfcstart.auto

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.net.AgentClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * Przekazuje powiadomienia z wybranych aplikacji na komputer (POST /notify).
 * Wymaga zgody w Ustawieniach Androida: Dostęp do powiadomień → NFC Start.
 */
class NotifyForwarder : NotificationListenerService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val recent = ArrayDeque<String>()

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        val n = sbn.notification ?: return
        if (sbn.isOngoing || n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
        if (sbn.packageName == packageName) return
        val extras = n.extras
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        val text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: extras.getCharSequence(Notification.EXTRA_TEXT))
            ?.toString().orEmpty()
        if (title.isBlank() && text.isBlank()) return
        // To samo powiadomienie bywa aktualizowane kilka razy – wysyłamy raz.
        val key = "${sbn.packageName}|$title|$text"
        if (key in recent) return
        recent.addLast(key)
        if (recent.size > 30) recent.removeFirst()

        scope.launch {
            val repo = Repository.get(applicationContext)
            val (on, packages) = repo.notifySettings.first()
            if (!on || sbn.packageName !in packages) return@launch
            val computer = repo.currentComputer()
            if (!computer.isPaired) return@launch
            val appName = runCatching {
                packageManager.getApplicationLabel(packageManager.getApplicationInfo(sbn.packageName, 0)).toString()
            }.getOrDefault(sbn.packageName)
            val msg = JsonObject(mapOf(
                "app" to JsonPrimitive(appName),
                "title" to JsonPrimitive(title.take(200)),
                "text" to JsonPrimitive(text.take(1000)),
            ))
            runCatching { AgentClient(computer, timeoutSeconds = 3).notify(msg) }
        }
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
