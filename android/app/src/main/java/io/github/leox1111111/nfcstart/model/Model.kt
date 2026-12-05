package io.github.leox1111111.nfcstart.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.net.URLDecoder
import java.security.SecureRandom

@Serializable
data class Step(
    @SerialName("app_id") val appId: String,
    @SerialName("app_name") val appName: String = "",
    val arg: String = "",
    val delay: Double = 0.0,
)

@Serializable
data class Setup(
    val id: String,
    val name: String,
    val steps: List<Step> = emptyList(),
    @SerialName("updated_at") val updatedAt: Double = 0.0,
) {
    companion object {
        private const val ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
        private val random = SecureRandom()

        fun newId(): String = (1..12).map { ALPHABET[random.nextInt(ALPHABET.length)] }.joinToString("")
    }
}

@Serializable
data class SetupList(
    @SerialName("updated_at") val updatedAt: Double = 0.0,
    val setups: List<Setup> = emptyList(),
)

@Serializable
data class AppInfo(
    val id: String,
    val name: String,
    val icon: String = "",
    @SerialName("accepts_arg") val acceptsArg: Boolean = false,
)

@Serializable
data class AppList(val apps: List<AppInfo> = emptyList())

@Serializable
data class AgentStatus(
    val version: String = "",
    val hostname: String = "",
    @SerialName("logged_in") val loggedIn: Boolean = false,
    @SerialName("helper_running") val helperRunning: Boolean = false,
    val queued: Int = 0,
    val status: String? = null,
)

data class Computer(
    val host: String = "",
    val port: Int = 8765,
    val token: String = "",
    val name: String = "",
    val mac: String = "",
    val wolEnabled: Boolean = false,
) {
    val isPaired: Boolean get() = host.isNotBlank() && token.isNotBlank()
    val baseUrl: String
        get() = if (host.contains(':')) "http://[$host]:$port" else "http://$host:$port"
}

/** Adres zapisywany na chipie: nfcstart://run/<id_setupu>. */
object TagUri {
    const val SCHEME = "nfcstart"
    private val ID = Regex("^[A-Za-z0-9_-]{1,64}$")

    fun build(setupId: String): String {
        require(ID.matches(setupId)) { "nieprawidłowe id setupu" }
        return "$SCHEME://run/$setupId"
    }

    /** Zwraca id setupu albo null. */
    fun parse(uri: String?): String? {
        if (uri == null) return null
        val trimmed = uri.trim()
        val prefix = "$SCHEME://run/"
        if (!trimmed.startsWith(prefix, ignoreCase = true)) return null
        val id = trimmed.substring(prefix.length).trimEnd('/').substringBefore('?').substringBefore('#')
        return if (ID.matches(id)) id else null
    }
}

/** Kod QR z agenta: nfcstart://pair?h=IP&p=PORT&t=TOKEN&n=NAZWA&m=MAC */
object PairingUri {
    fun parse(text: String?): Computer? {
        if (text == null) return null
        val trimmed = text.trim()
        val prefix = "nfcstart://pair?"
        if (!trimmed.startsWith(prefix)) return null
        val params = trimmed.substring(prefix.length).split('&').mapNotNull { part ->
            val idx = part.indexOf('=')
            if (idx <= 0) null else {
                URLDecoder.decode(part.substring(0, idx), "UTF-8") to
                    URLDecoder.decode(part.substring(idx + 1), "UTF-8")
            }
        }.toMap()
        val host = params["h"].orEmpty()
        val token = params["t"].orEmpty()
        val port = params["p"]?.toIntOrNull() ?: return null
        if (host.isBlank() || token.isBlank() || port !in 1..65535) return null
        val mac = params["m"].orEmpty()
        return Computer(
            host = host,
            port = port,
            token = token,
            name = params["n"].orEmpty(),
            mac = mac,
            wolEnabled = false,
        )
    }
}
