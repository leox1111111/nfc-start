package io.github.leox1111111.nfcstart

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.nfc.NdefMessage
import android.nfc.NfcAdapter
import android.os.Build
import android.os.Bundle
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.widget.Toast
import io.github.leox1111111.nfcstart.model.TagUri
import io.github.leox1111111.nfcstart.work.RunSetupWorker

/**
 * Aktywność bez interfejsu. Android uruchamia ją po przyłożeniu chipa
 * z adresem nfcstart://run/<id>. Zleca wysłanie polecenia i od razu się zamyka.
 */
class RunFromTagActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handle(intent)
        finish()
    }

    private fun handle(intent: Intent?) {
        val setupId = TagUri.parse(intent?.dataString) ?: TagUri.parse(uriFromNdef(intent))
        if (setupId == null) {
            Toast.makeText(applicationContext, "NFC Start: nieznany chip", Toast.LENGTH_SHORT).show()
            return
        }
        if (isDuplicate(setupId)) return
        val source = if (intent?.action == NfcAdapter.ACTION_NDEF_DISCOVERED) "nfc" else "intent"
        RunSetupWorker.enqueue(applicationContext, setupId, source)
        vibrate(applicationContext)
        Toast.makeText(applicationContext, "NFC Start: wysyłam…", Toast.LENGTH_SHORT).show()
    }

    /** Chroni przed podwójnym odczytem tego samego chipa w ciągu kilku sekund. */
    private fun isDuplicate(setupId: String): Boolean {
        val prefs = getSharedPreferences("tag_debounce", MODE_PRIVATE)
        val now = System.currentTimeMillis()
        val last = prefs.getLong(setupId, 0)
        if (now - last < 4000) return true
        prefs.edit().putLong(setupId, now).apply()
        return false
    }

    @Suppress("DEPRECATION")
    private fun uriFromNdef(intent: Intent?): String? {
        val raw = if (Build.VERSION.SDK_INT >= 33) {
            intent?.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES, NdefMessage::class.java)
        } else {
            intent?.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES)
        } ?: return null
        return raw.filterIsInstance<NdefMessage>()
            .flatMap { it.records.toList() }
            .firstNotNullOfOrNull { it.toUri()?.toString()?.takeIf { u -> TagUri.parse(u) != null } }
    }

    companion object {
        fun vibrate(context: Context) {
            val vibrator = if (Build.VERSION.SDK_INT >= 31) {
                context.getSystemService(VibratorManager::class.java)?.defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                context.getSystemService(Vibrator::class.java)
            }
            vibrator?.vibrate(VibrationEffect.createOneShot(60, VibrationEffect.DEFAULT_AMPLITUDE))
        }
    }
}
