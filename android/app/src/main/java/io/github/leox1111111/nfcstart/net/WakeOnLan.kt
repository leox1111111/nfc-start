package io.github.leox1111111.nfcstart.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

object WakeOnLan {
    private val MAC = Regex("^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")

    fun isValidMac(mac: String): Boolean = MAC.matches(mac.trim())

    fun macBytes(mac: String): ByteArray {
        require(isValidMac(mac)) { "nieprawidłowy adres MAC" }
        return mac.trim().split(':', '-').map { it.toInt(16).toByte() }.toByteArray()
    }

    /** Pakiet "magic packet": 6 x 0xFF + 16 x MAC. */
    fun magicPacket(mac: String): ByteArray {
        val macBytes = macBytes(mac)
        val packet = ByteArray(6 + 16 * 6)
        for (i in 0 until 6) packet[i] = 0xFF.toByte()
        for (i in 0 until 16) macBytes.copyInto(packet, 6 + i * 6)
        return packet
    }

    /** Adres rozgłoszeniowy /24 dla IPv4, np. 192.168.1.20 -> 192.168.1.255. */
    fun subnetBroadcast(host: String): String? {
        val parts = host.split('.')
        if (parts.size != 4 || parts.any { it.toIntOrNull() !in 0..255 }) return null
        return "${parts[0]}.${parts[1]}.${parts[2]}.255"
    }

    suspend fun send(mac: String, host: String) = withContext(Dispatchers.IO) {
        val data = magicPacket(mac)
        val targets = listOfNotNull("255.255.255.255", subnetBroadcast(host))
        DatagramSocket().use { socket ->
            socket.broadcast = true
            for (target in targets) {
                for (port in intArrayOf(9, 7)) {
                    runCatching {
                        socket.send(DatagramPacket(data, data.size, InetAddress.getByName(target), port))
                    }
                }
            }
        }
    }
}
