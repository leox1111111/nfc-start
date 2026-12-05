package io.github.leox1111111.nfcstart.nfc

import android.nfc.NdefMessage
import android.nfc.NdefRecord
import android.nfc.Tag
import android.nfc.tech.Ndef
import android.nfc.tech.NdefFormatable
import io.github.leox1111111.nfcstart.model.TagUri

object TagWriter {
    /** Rekord URI nfcstart://run/<id> + rekord aplikacji (AAR), żeby chip otwierał tę aplikację. */
    fun message(setupId: String, packageName: String): NdefMessage = NdefMessage(
        arrayOf(
            NdefRecord.createUri(TagUri.build(setupId)),
            NdefRecord.createApplicationRecord(packageName),
        ),
    )

    /** Zapisuje chip. Zwraca null przy sukcesie albo opis błędu. Wywoływać poza wątkiem UI. */
    fun write(tag: Tag, message: NdefMessage): String? {
        val size = message.toByteArray().size
        Ndef.get(tag)?.let { ndef ->
            return try {
                ndef.connect()
                when {
                    !ndef.isWritable -> "Chip jest zablokowany do zapisu"
                    ndef.maxSize < size -> "Za mały chip (${ndef.maxSize} B, potrzeba $size B)"
                    else -> {
                        ndef.writeNdefMessage(message)
                        null
                    }
                }
            } catch (e: Exception) {
                "Błąd zapisu: ${e.message ?: e.javaClass.simpleName}. Przytrzymaj chip dłużej."
            } finally {
                runCatching { ndef.close() }
            }
        }
        NdefFormatable.get(tag)?.let { formatable ->
            return try {
                formatable.connect()
                formatable.format(message)
                null
            } catch (e: Exception) {
                "Błąd formatowania: ${e.message ?: e.javaClass.simpleName}"
            } finally {
                runCatching { formatable.close() }
            }
        }
        return "Ten chip nie obsługuje NDEF"
    }
}
