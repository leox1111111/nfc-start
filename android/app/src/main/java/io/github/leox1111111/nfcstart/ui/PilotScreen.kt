package io.github.leox1111111.nfcstart.ui

import android.content.ContentValues
import android.graphics.BitmapFactory
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.net.AgentClient
import io.github.leox1111111.nfcstart.net.RemoteSocket
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

private const val SENSITIVITY = 1.6f

@Composable
fun PilotScreen(vm: MainViewModel, modifier: Modifier) {
    val computer by vm.computer.collectAsState()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var online by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf<String?>(null) }
    var text by remember { mutableStateOf("") }
    var shot by remember { mutableStateOf<ByteArray?>(null) }
    var shotLoading by remember { mutableStateOf(false) }
    var confirmPower by remember { mutableStateOf<Pair<String, String>?>(null) }
    var sub by remember { mutableStateOf<String?>(null) }
    when (sub) {
        "live" -> { LiveViewScreen(vm, modifier) { sub = null }; return }
        "apps" -> { AppsScreen(vm, modifier) { sub = null }; return }
        "files" -> { FilesScreen(vm, modifier) { sub = null }; return }
        "windows" -> { WindowsScreen(vm, modifier) { sub = null }; return }
    }

    val socket = remember(computer) {
        if (computer.isPaired) RemoteSocket(computer) { ok, msg -> online = ok; info = msg } else null
    }
    DisposableEffect(socket) {
        socket?.connect()
        onDispose { socket?.close() }
    }

    fun command(vararg pairs: Pair<String, String>) {
        scope.launch {
            val msg = JsonObject(pairs.associate { it.first to JsonPrimitive(it.second) })
            runCatching { AgentClient(computer).control(msg) }
                .onSuccess { if (!it.ok) vm.showMessage(it.message) }
                .onFailure { vm.showMessage("Brak połączenia z komputerem") }
        }
    }

    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("// REMOTE", style = MaterialTheme.typography.labelMedium, color = Neon.Magenta)
        Text("PILOT", style = MaterialTheme.typography.headlineMedium)
        if (!computer.isPaired) {
            Text("Najpierw sparuj komputer (zakładka Komputer).")
            return@Column
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            OutlinedButton(onClick = { sub = "live" }, Modifier.weight(1f)) { Text("PODGLĄD", style = MaterialTheme.typography.labelSmall) }
            OutlinedButton(onClick = { sub = "apps" }, Modifier.weight(1f)) { Text("APLIKACJE", style = MaterialTheme.typography.labelSmall) }
            OutlinedButton(onClick = { sub = "files" }, Modifier.weight(1f)) { Text("PLIKI", style = MaterialTheme.typography.labelSmall) }
        }
        OutlinedButton(onClick = { sub = "windows" }, Modifier.fillMaxWidth()) {
            Text("OKNA NA PULPICIE", style = MaterialTheme.typography.labelSmall)
        }
        Text(
            (if (online) "ONLINE" else "OFFLINE") + (info?.let { " – $it" } ?: ""),
            color = if (online) Neon.Green else Neon.Red,
            style = MaterialTheme.typography.bodySmall,
        )

        // Touchpad: przesuwanie = mysz, stuknięcie = klik, dwa stuknięcia = podwójny, przytrzymanie = prawy.
        Row(Modifier.fillMaxWidth().height(260.dp)) {
            var accX = 0f
            var accY = 0f
            Box(
                Modifier.weight(1f).fillMaxSize()
                    .border(1.dp, Neon.Cyan)
                    .background(Neon.Surface)
                    .pointerInput(socket) {
                        detectTapGestures(
                            onTap = { socket?.send("t" to "click", "b" to "left") },
                            onDoubleTap = { socket?.send("t" to "click", "b" to "left", "double" to true) },
                            onLongPress = { socket?.send("t" to "click", "b" to "right") },
                        )
                    }
                    .pointerInput(socket) {
                        detectDragGestures { change, drag ->
                            change.consume()
                            accX += drag.x * SENSITIVITY
                            accY += drag.y * SENSITIVITY
                            val dx = accX.toInt()
                            val dy = accY.toInt()
                            if (dx != 0 || dy != 0) {
                                accX -= dx
                                accY -= dy
                                socket?.send("t" to "move", "dx" to dx, "dy" to dy)
                            }
                        }
                    },
                contentAlignment = Alignment.Center,
            ) { Text("TOUCHPAD", color = Neon.Muted) }
            // Pasek przewijania
            var accScroll = 0f
            Box(
                Modifier.width(44.dp).fillMaxSize()
                    .border(1.dp, Neon.Magenta)
                    .pointerInput(socket) {
                        detectVerticalDragGestures { change, dy ->
                            change.consume()
                            accScroll += dy
                            val steps = (accScroll / 40f).toInt()
                            if (steps != 0) {
                                accScroll -= steps * 40f
                                socket?.send("t" to "scroll", "dy" to -steps)
                            }
                        }
                    },
                contentAlignment = Alignment.Center,
            ) { Text("⇅", color = Neon.Magenta) }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { socket?.send("t" to "click", "b" to "left") }, Modifier.weight(1f)) { Text("LEWY") }
            OutlinedButton(onClick = { socket?.send("t" to "click", "b" to "right") }, Modifier.weight(1f)) { Text("PRAWY") }
        }

        Text("MUZYKA I DŹWIĘK", style = MaterialTheme.typography.titleMedium, color = Neon.Cyan)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            OutlinedButton(onClick = { command("t" to "media", "c" to "previous") }, Modifier.weight(1f)) { Text("|<<") }
            Button(onClick = { command("t" to "media", "c" to "play-pause") }, Modifier.weight(1f)) { Text(">||") }
            OutlinedButton(onClick = { command("t" to "media", "c" to "next") }, Modifier.weight(1f)) { Text(">>|") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            OutlinedButton(onClick = { command("t" to "volume", "c" to "down") }, Modifier.weight(1f)) { Text("VOL -") }
            OutlinedButton(onClick = { command("t" to "volume", "c" to "mute") }, Modifier.weight(1f)) { Text("MUTE") }
            OutlinedButton(onClick = { command("t" to "volume", "c" to "up") }, Modifier.weight(1f)) { Text("VOL +") }
        }

        Text("KLAWIATURA", style = MaterialTheme.typography.titleMedium, color = Neon.Cyan)
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = text,
                onValueChange = { text = it.take(500) },
                label = { Text("Tekst do wpisania") },
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = {
                if (text.isNotEmpty()) socket?.send("t" to "text", "s" to text)
                text = ""
            }) { Text("WPISZ") }
        }
        val keys = listOf("enter" to "ENTER", "backspace" to "⌫", "esc" to "ESC", "tab" to "TAB")
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            keys.forEach { (k, label) ->
                OutlinedButton(onClick = { socket?.send("t" to "key", "k" to k) }, Modifier.weight(1f)) { Text(label) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("left" to "←", "up" to "↑", "down" to "↓", "right" to "→").forEach { (k, label) ->
                OutlinedButton(onClick = { socket?.send("t" to "key", "k" to k) }, Modifier.weight(1f)) { Text(label) }
            }
        }
        val shortcuts = listOf("alt_tab" to "ALT+TAB", "ctrl_c" to "CTRL+C", "ctrl_v" to "CTRL+V",
            "ctrl_z" to "CTRL+Z", "alt_f4" to "ALT+F4", "super" to "SUPER")
        shortcuts.chunked(3).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                row.forEach { (k, label) ->
                    OutlinedButton(onClick = { socket?.send("t" to "shortcut", "k" to k) }, Modifier.weight(1f)) {
                        Text(label, style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
        }

        Text("EKRAN I ZASILANIE", style = MaterialTheme.typography.titleMedium, color = Neon.Cyan)
        Button(
            onClick = {
                shotLoading = true
                scope.launch {
                    runCatching { AgentClient(computer, timeoutSeconds = 10).screenshot() }
                        .onSuccess { shot = it }
                        .onFailure { vm.showMessage("Zrzut ekranu: ${it.message}") }
                    shotLoading = false
                }
            },
            enabled = !shotLoading,
            modifier = Modifier.fillMaxWidth(),
        ) { Text(if (shotLoading) "ROBIĘ ZRZUT…" else "ZRZUT EKRANU") }
        val power = listOf(
            "lock" to "ZABLOKUJ", "suspend" to "UŚPIJ", "reboot" to "RESTART", "poweroff" to "WYŁĄCZ",
        )
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            power.forEach { (c, label) ->
                OutlinedButton(
                    onClick = { if (c == "lock") command("t" to "power", "c" to c) else confirmPower = c to label },
                    border = BorderStroke(1.dp, if (c == "poweroff") Neon.Red else Neon.Magenta),
                    modifier = Modifier.weight(1f),
                ) { Text(label, style = MaterialTheme.typography.labelSmall) }
            }
        }
    }

    confirmPower?.let { (c, label) ->
        AlertDialog(
            onDismissRequest = { confirmPower = null },
            title = { Text("$label komputer?") },
            text = { Text("Niezapisana praca na komputerze może przepaść.") },
            confirmButton = {
                TextButton(onClick = {
                    command("t" to "power", "c" to c)
                    confirmPower = null
                }) { Text(label) }
            },
            dismissButton = { TextButton(onClick = { confirmPower = null }) { Text("Anuluj") } },
        )
    }

    shot?.let { bytes ->
        val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
        AlertDialog(
            onDismissRequest = { shot = null },
            title = { Text("Ekran komputera") },
            text = {
                if (bitmap != null) {
                    Image(bitmap.asImageBitmap(), contentDescription = "Zrzut ekranu",
                        contentScale = ContentScale.Fit, modifier = Modifier.fillMaxWidth())
                } else {
                    Text("Nie udało się odczytać obrazu.")
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { saveToGallery(context, bytes) }
                        vm.showMessage(if (ok) "Zapisano w Obrazy/NFC Start" else "Nie zapisano")
                    }
                    shot = null
                }) { Text("ZAPISZ") }
            },
            dismissButton = { TextButton(onClick = { shot = null }) { Text("ZAMKNIJ") } },
        )
    }
}

private fun saveToGallery(context: android.content.Context, png: ByteArray): Boolean = runCatching {
    val name = "ekran-${System.currentTimeMillis()}.png"
    if (Build.VERSION.SDK_INT >= 29) {
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, name)
            put(MediaStore.Images.Media.MIME_TYPE, "image/png")
            put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/NFC Start")
        }
        val uri = context.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)!!
        context.contentResolver.openOutputStream(uri)!!.use { it.write(png) }
    } else {
        val dir = java.io.File(context.getExternalFilesDir(Environment.DIRECTORY_PICTURES), "NFC Start").apply { mkdirs() }
        java.io.File(dir, name).writeBytes(png)
    }
    true
}.getOrDefault(false)
