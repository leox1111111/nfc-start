package io.github.leox1111111.nfcstart.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import java.net.URLDecoder
import java.security.SecureRandom

@Serializable
data class Step(
    /** "app" albo akcja z [StepKind]. Stare setupy nie mają tego pola – domyślnie "app". */
    val kind: String = StepKind.APP,
    @SerialName("app_id") val appId: String = "",
    @SerialName("app_name") val appName: String = "",
    val arg: String = "",
    val delay: Double = 0.0,
    val shuffle: Boolean = false,
) {
    val isApp: Boolean get() = kind == StepKind.APP

    /** Opis do listy setupów. */
    fun label(): String = when (kind) {
        StepKind.APP -> appName.ifBlank { appId }
        StepKind.VOLUME, StepKind.BRIGHTNESS -> "${StepKind.label(kind)} $arg%"
        StepKind.THEME -> if (arg == "dark") "Motyw ciemny" else "Motyw jasny"
        StepKind.MUTE, StepKind.UNMUTE, StepKind.LOCK, StepKind.SUSPEND, StepKind.POWEROFF, StepKind.REBOOT ->
            StepKind.label(kind)
        else -> "${StepKind.label(kind)}: $arg"
    }
}

/** Typy kroków obsługiwane przez agenta 0.2.0+. */
object StepKind {
    const val APP = "app"
    const val OPEN_FOLDER = "open_folder"
    const val OPEN_FILE = "open_file"
    const val VOLUME = "volume"
    const val MUTE = "mute"
    const val UNMUTE = "unmute"
    const val BRIGHTNESS = "brightness"
    const val WALLPAPER = "wallpaper"
    const val THEME = "theme"
    const val AUDIO_OUTPUT = "audio_output"
    const val MUSIC = "music"
    const val LOCK = "lock"
    const val SUSPEND = "suspend"
    const val POWEROFF = "poweroff"
    const val REBOOT = "reboot"

    /** Akcje w kolejności wyświetlania w menu "Dodaj akcję". */
    val ACTIONS = listOf(
        MUSIC to "Muzyka (Leox Player)",
        OPEN_FOLDER to "Otwórz folder",
        OPEN_FILE to "Otwórz plik",
        VOLUME to "Głośność",
        MUTE to "Wycisz dźwięk",
        UNMUTE to "Włącz dźwięk",
        AUDIO_OUTPUT to "Wyjście audio",
        BRIGHTNESS to "Jasność ekranu",
        WALLPAPER to "Tapeta",
        THEME to "Motyw ciemny/jasny",
        LOCK to "Zablokuj ekran",
        SUSPEND to "Uśpij komputer",
        POWEROFF to "Wyłącz komputer",
        REBOOT to "Uruchom ponownie",
    )

    fun label(kind: String): String = ACTIONS.firstOrNull { it.first == kind }?.second ?: "Aplikacja"

    fun defaultArg(kind: String): String = when (kind) {
        VOLUME -> "50"
        BRIGHTNESS -> "70"
        THEME -> "dark"
        OPEN_FOLDER -> "~/"
        else -> ""
    }

    /** Kroki, które Koniec pracy potrafi zamknąć. */
    fun closable(kind: String): Boolean = kind == APP || kind == MUSIC
}

@Serializable
data class Setup(
    val id: String,
    val name: String,
    val steps: List<Step> = emptyList(),
    @SerialName("updated_at") val updatedAt: Double = 0.0,
    /** Gdy ekran komputera jest zablokowany: "wait" | "run" (w tle) | "unlock" (odblokuj na chwilę). */
    val locked: String = LOCKED_WAIT,
    /** Aplikacja (id .desktop), która po uruchomieniu zostaje na wierzchu; reszta okien zminimalizowana. */
    val focus: String = "",
) {
    companion object {
        const val LOCKED_WAIT = "wait"
        const val LOCKED_RUN = "run"
        const val LOCKED_UNLOCK = "unlock"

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
    val features: List<String> = emptyList(),
)

@Serializable
data class AudioOutput(val name: String, val description: String = "")

@Serializable
data class AudioOutputList(val outputs: List<AudioOutput> = emptyList())

@Serializable
data class HistoryEntry(
    val id: String = "",
    val time: Double = 0.0,
    val setup: String = "",
    val action: String = "run",
    val source: String = "",
    val state: String = "received",
    val errors: Int = 0,
    val hidden: Boolean = false,
) {
    fun stateLabel(): String = when (state) {
        "done" -> "OK"
        "errors" -> "błędy: $errors"
        "cancelled" -> "anulowano"
        else -> "w kolejce"
    }
}

@Serializable
data class HistoryList(val history: List<HistoryEntry> = emptyList())

@Serializable
data class OutboxFile(val id: String, val name: String, val size: Long = 0, val time: Double = 0.0)

@Serializable
data class OutboxList(val files: List<OutboxFile> = emptyList())

@Serializable
data class DesktopWindow(
    val id: Long,
    val title: String = "",
    @SerialName("wm_class") val wmClass: String = "",
    @SerialName("app_id") val appId: String = "",
    val minimized: Boolean = false,
    val focused: Boolean = false,
)

@Serializable
data class WindowList(val windows: List<DesktopWindow> = emptyList())

@Serializable
data class ControlResult(val ok: Boolean = false, val message: String = "")

@Serializable
data class MusicInfo(val installed: Boolean = false, val playlists: List<String> = emptyList())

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
