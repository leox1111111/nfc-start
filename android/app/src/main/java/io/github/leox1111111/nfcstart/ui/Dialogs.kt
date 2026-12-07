package io.github.leox1111111.nfcstart.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.nfc.NfcAdapter
import android.provider.Settings
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import io.github.leox1111111.nfcstart.AppsState
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.RunFromTagActivity
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.nfc.TagWriter

@Composable
fun AppPickerDialog(vm: MainViewModel, onDismiss: () -> Unit, onPick: (AppInfo) -> Unit) {
    val state by vm.apps.collectAsState()
    var query by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { vm.loadApps() }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Wybierz aplikację") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    label = { Text("Szukaj albo wpisz id pliku .desktop") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                when (val s = state) {
                    is AppsState.Loading, AppsState.Idle -> CircularProgressIndicator()
                    is AppsState.Error -> Text(s.message, color = MaterialTheme.colorScheme.error)
                    is AppsState.Loaded -> {
                        val filtered = s.apps.filter {
                            query.isBlank() || it.name.contains(query, true) || it.id.contains(query, true)
                        }
                        LazyColumn(Modifier.heightIn(max = 380.dp)) {
                            items(filtered, key = { it.id }) { app ->
                                Column(
                                    Modifier.fillMaxWidth().clickable { onPick(app) }.padding(vertical = 10.dp),
                                ) {
                                    Text(app.name, style = MaterialTheme.typography.bodyLarge)
                                    Text(app.id, style = MaterialTheme.typography.bodySmall)
                                }
                                HorizontalDivider()
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            val manual = query.trim()
            if (manual.endsWith(".desktop")) {
                TextButton(onClick = { onPick(AppInfo(id = manual, name = manual.removeSuffix(".desktop"))) }) {
                    Text("Dodaj „$manual”")
                }
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Anuluj") } },
    )
}

private fun Context.findActivity(): Activity? {
    var ctx: Context? = this
    while (ctx is ContextWrapper) {
        if (ctx is Activity) return ctx
        ctx = ctx.baseContext
    }
    return null
}

/** Tryb zapisu: przyłóż chip, aplikacja zapisuje nfcstart://run/<id>. */
@Composable
fun WriteTagDialog(setupId: String, setupName: String, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val activity = context.findActivity()
    val adapter = remember { NfcAdapter.getDefaultAdapter(context) }
    var status by remember { mutableStateOf("Przyłóż chip NFC do tyłu telefonu…") }
    var done by remember { mutableStateOf(false) }

    if (adapter != null && adapter.isEnabled && activity != null) {
        DisposableEffect(setupId) {
            val message = TagWriter.message(setupId, context.packageName)
            val flags = NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V or
                NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS
            adapter.enableReaderMode(activity, { tag ->
                if (done) return@enableReaderMode
                val error = TagWriter.write(tag, message)
                activity.runOnUiThread {
                    if (error == null) {
                        done = true
                        status = "Zapisano chip dla „$setupName”. Możesz go już używać."
                        RunFromTagActivity.vibrate(context)
                    } else {
                        status = "$error\nSpróbuj ponownie."
                    }
                }
            }, flags, null)
            onDispose { runCatching { adapter.disableReaderMode(activity) } }
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Zapis chipa NFC") },
        text = {
            Text(
                when {
                    adapter == null -> "Ten telefon nie ma NFC."
                    !adapter.isEnabled -> "NFC jest wyłączone. Włącz je w ustawieniach."
                    else -> status
                },
            )
        },
        confirmButton = {
            if (adapter != null && !adapter.isEnabled) {
                TextButton(onClick = { context.startActivity(Intent(Settings.ACTION_NFC_SETTINGS)) }) {
                    Text("Ustawienia NFC")
                }
            } else {
                TextButton(onClick = onDismiss) { Text(if (done) "Gotowe" else "Anuluj") }
            }
        },
    )
}

/** Wybór wyjścia audio albo playlisty Leox Player z listy pobranej z komputera. */
@Composable
fun ValuePickerDialog(vm: MainViewModel, music: Boolean, onDismiss: () -> Unit, onPick: (String) -> Unit) {
    val outputs by vm.audioOutputs.collectAsState()
    val musicInfo by vm.music.collectAsState()
    LaunchedEffect(music) { if (music) vm.loadMusic() else vm.loadAudioOutputs() }

    val items: List<Pair<String, String>>? = if (music) {
        musicInfo?.playlists?.map { it to it }
    } else {
        outputs?.map { it.description.ifBlank { it.name } to it.name }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (music) "Playlista Leox Player" else "Wyjście audio") },
        text = {
            Column {
                if (music && musicInfo?.installed == false) {
                    Text(
                        "Na komputerze nie ma Leox Player. Zainstaluj go, a playlisty pojawią się tutaj.",
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                when {
                    items == null -> CircularProgressIndicator()
                    items.isEmpty() -> Text("Brak pozycji. Możesz wpisać nazwę ręcznie.")
                    else -> LazyColumn(Modifier.heightIn(max = 380.dp)) {
                        items(items, key = { it.second }) { (label, value) ->
                            Text(
                                label,
                                modifier = Modifier.fillMaxWidth().clickable { onPick(label.takeIf { music } ?: value) }
                                    .padding(vertical = 12.dp),
                            )
                            HorizontalDivider()
                        }
                    }
                }
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onDismiss) { Text("Zamknij") } },
    )
}

/** Diagnostyka: przyłóż dowolny chip, aplikacja pokazuje typ i zawartość. */
@Composable
fun CheckTagDialog(vm: MainViewModel, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val activity = context.findActivity()
    val adapter = remember { NfcAdapter.getDefaultAdapter(context) }
    val setups by vm.setups.collectAsState()
    var report by remember { mutableStateOf<io.github.leox1111111.nfcstart.nfc.TagReport?>(null) }

    if (adapter != null && adapter.isEnabled && activity != null) {
        DisposableEffect(Unit) {
            val flags = NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V or
                NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS
            adapter.enableReaderMode(activity, { tag ->
                val r = io.github.leox1111111.nfcstart.nfc.TagInspector.inspect(tag)
                activity.runOnUiThread {
                    report = r
                    RunFromTagActivity.vibrate(context)
                }
            }, flags, null)
            onDispose { runCatching { adapter.disableReaderMode(activity) } }
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Sprawdź chip") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                when {
                    adapter == null -> Text("Ten telefon nie ma NFC.")
                    !adapter.isEnabled -> Text("NFC jest wyłączone. Włącz: Ustawienia → Połączenia → NFC i płatności zbliżeniowe.")
                    report == null -> Text("Przyłóż chip do środka pleców telefonu i przytrzymaj 1–2 s…")
                    else -> {
                        val r = report!!
                        Text(r.type, style = MaterialTheme.typography.titleMedium,
                            color = if (r.ok) io.github.leox1111111.nfcstart.Neon.Green else io.github.leox1111111.nfcstart.Neon.Red)
                        r.lines.forEach { Text(it, style = MaterialTheme.typography.bodySmall) }
                        r.setupId?.let { id ->
                            val name = setups.firstOrNull { it.id == id }?.name
                            Text(
                                if (name != null) "Setup na chipie: $name – chip jest OK."
                                else "Setup z chipa ($id) nie istnieje w aplikacji – zapisz chip ponownie.",
                                color = io.github.leox1111111.nfcstart.Neon.Yellow,
                            )
                        }
                        Text("Możesz przyłożyć kolejny chip.", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        },
        confirmButton = {
            if (adapter != null && !adapter.isEnabled) {
                TextButton(onClick = { context.startActivity(Intent(Settings.ACTION_NFC_SETTINGS)) }) { Text("Ustawienia NFC") }
            } else {
                TextButton(onClick = onDismiss) { Text("Zamknij") }
            }
        },
    )
}
