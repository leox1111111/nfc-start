package io.github.leox1111111.nfcstart.nfc

import android.nfc.Tag
import android.nfc.tech.MifareClassic
import android.nfc.tech.MifareUltralight
import android.nfc.tech.Ndef
import android.nfc.tech.NdefFormatable
import android.nfc.tech.NfcA
import io.github.leox1111111.nfcstart.model.TagUri

/** Wynik sprawdzenia chipa: typ, zawartość i podpowiedź, co z nim zrobić. */
data class TagReport(
    val type: String,
    val ok: Boolean,
    val lines: List<String>,
    val setupId: String?,
)

object TagInspector {

    /** SAK 0x08/0x18/0x09 to MIFARE Classic – wiele telefonów (np. Samsung serii A) go nie obsługuje. */
    fun isMifareClassicSak(sak: Int): Boolean = sak == 0x08 || sak == 0x18 || sak == 0x09 || sak == 0x88

    fun inspect(tag: Tag): TagReport {
        val techs = tag.techList.map { it.substringAfterLast('.') }
        val lines = mutableListOf<String>()
        lines += "Technologie: ${techs.joinToString(", ")}"
        lines += "UID: ${tag.id.joinToString(":") { "%02X".format(it) }}"

        val nfcA = NfcA.get(tag)
        val sak = nfcA?.sak?.toInt()?.and(0xFF)
        val classic = "MifareClassic" in techs || (sak != null && isMifareClassicSak(sak) && Ndef.get(tag) == null)
        var type = when {
            classic -> "MIFARE Classic"
            MifareUltralight.get(tag) != null -> "NTAG / MIFARE Ultralight"
            "IsoDep" in techs -> "karta ISO-DEP (np. płatnicza, legitymacja)"
            "NfcV" in techs -> "NFC-V (ICODE)"
            else -> "inny"
        }

        val ndef = Ndef.get(tag)
        if (ndef == null) {
            val formatable = NdefFormatable.get(tag) != null
            if (classic && MifareClassic.get(tag) == null) {
                lines += "Ten telefon nie obsługuje chipów MIFARE Classic – nie da się ich odczytać ani zapisać."
                lines += "Kup naklejki lub breloki NTAG213 / NTAG215 / NTAG216."
                return TagReport(type, false, lines, null)
            }
            if (formatable) {
                lines += "Chip jest pusty (niesformatowany). Zapis z aplikacji go sformatuje – to normalne."
                return TagReport(type, true, lines, null)
            }
            lines += "Chip nie obsługuje formatu NDEF – NFC Start nie może go użyć."
            return TagReport(type, false, lines, null)
        }

        var setupId: String? = null
        try {
            ndef.connect()
            type = when (ndef.type) {
                Ndef.NFC_FORUM_TYPE_2 -> if (type.startsWith("NTAG")) type else "NFC Forum Typ 2"
                Ndef.NFC_FORUM_TYPE_4 -> "NFC Forum Typ 4"
                Ndef.MIFARE_CLASSIC -> "MIFARE Classic (NDEF)"
                else -> type
            }
            lines += "Pojemność: ${ndef.maxSize} B, zapis: ${if (ndef.isWritable) "możliwy" else "ZABLOKOWANY"}"
            val msg = runCatching { ndef.ndefMessage }.getOrNull()
            if (msg == null || msg.records.isEmpty()) {
                lines += "Chip jest pusty – zapisz na nim setup."
            } else {
                msg.records.forEachIndexed { i, r ->
                    val uri = r.toUri()?.toString()
                    val aar = r.tnf == android.nfc.NdefRecord.TNF_EXTERNAL_TYPE &&
                        String(r.type) == "android.com:pkg"
                    lines += "Rekord ${i + 1}: " + when {
                        uri != null -> uri
                        aar -> "aplikacja ${String(r.payload)}"
                        else -> "dane (${r.payload.size} B)"
                    }
                    if (setupId == null) setupId = TagUri.parse(uri)
                }
                if (setupId == null) lines += "Na chipie nie ma setupu NFC Start – zapisz go z edycji setupu."
            }
        } catch (e: Exception) {
            lines += "Błąd odczytu: ${e.message ?: e.javaClass.simpleName}. Przytrzymaj chip dłużej na środku pleców telefonu."
            return TagReport(type, false, lines, null)
        } finally {
            runCatching { ndef.close() }
        }
        return TagReport(type, ndef.isWritable || setupId != null, lines, setupId)
    }
}
