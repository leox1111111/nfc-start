package io.github.leox1111111.nfcstart.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import io.github.leox1111111.nfcstart.BuildConfig
import io.github.leox1111111.nfcstart.Connection
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.model.PairingUri
import io.github.leox1111111.nfcstart.net.WakeOnLan
import androidx.activity.compose.rememberLauncherForActivityResult

@Composable
fun ComputerScreen(vm: MainViewModel, modifier: Modifier) {
    val computer by vm.computer.collectAsState()
    val connection by vm.connection.collectAsState()
    var manual by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }
    var checkTag by remember { mutableStateOf(false) }
    var showStats by remember { mutableStateOf(false) }
    var settings by remember { mutableStateOf(false) }
    if (settings) {
        SettingsScreen(vm, modifier, onBack = { settings = false })
        return
    }
    val history by vm.history.collectAsState()
    var mac by remember(computer.mac) { mutableStateOf(computer.mac) }

    LaunchedEffect(Unit) { vm.checkConnection() }

    val scanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        val text = result.contents ?: return@rememberLauncherForActivityResult
        val parsed = PairingUri.parse(text)
        if (parsed == null) vm.showMessage("To nie jest kod NFC Start") else vm.pair(parsed)
    }

    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("// LINK", style = MaterialTheme.typography.labelMedium, color = Neon.Magenta)
        Text("KOMPUTER", style = MaterialTheme.typography.headlineMedium)

        Card(
            modifier = Modifier.fillMaxWidth(),
            border = BorderStroke(1.dp, Neon.Cyan.copy(alpha = 0.6f)),
            colors = CardDefaults.cardColors(containerColor = Neon.Surface),
        ) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                val (text, color) = when (val c = connection) {
                    is Connection.Ok -> "ONLINE" to Neon.Green
                    is Connection.Error -> "OFFLINE" to Neon.Red
                    Connection.NotPaired -> "NIESPAROWANY" to MaterialTheme.colorScheme.onSurfaceVariant
                    else -> "Sprawdzam…" to MaterialTheme.colorScheme.onSurfaceVariant
                }
                Text(text, color = color, style = MaterialTheme.typography.titleLarge)
                if (computer.isPaired) {
                    Text("${computer.name.ifBlank { "komputer" }} – ${computer.host}:${computer.port}")
                }
                when (val c = connection) {
                    is Connection.Ok -> Text(
                        if (c.status.loggedIn) "Użytkownik zalogowany – setup uruchomi się od razu"
                        else "Nikt nie jest zalogowany – setup pokaże się po zalogowaniu",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    is Connection.Error -> Text(c.message, style = MaterialTheme.typography.bodyMedium)
                    else -> {}
                }
                (connection as? Connection.Ok)?.status?.let { st ->
                    Text("Agent v${st.version}", style = MaterialTheme.typography.bodySmall)
                    if ("actions" !in st.features) {
                        Text(
                            "Stary agent: akcje i Koniec pracy nie zadziałają. Zainstaluj go ponownie " +
                                "(install.sh) – od wersji 0.2.0 aktualizuje się sam.",
                            color = Neon.Yellow,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }
        }

        Button(
            onClick = {
                scanner.launch(
                    ScanOptions()
                        .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                        .setPrompt("Zeskanuj kod z polecenia: nfc-start pair")
                        .setBeepEnabled(false)
                        .setOrientationLocked(false),
                )
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text(if (computer.isPaired) "Sparuj ponownie (skanuj kod QR)" else "Sparuj: skanuj kod QR") }

        OutlinedButton(onClick = { manual = true }, modifier = Modifier.fillMaxWidth()) {
            Text("Wklej kod parowania ręcznie")
        }

        if (computer.isPaired) SystemCard(vm)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { settings = true }, modifier = Modifier.weight(1f)) { Text("USTAWIENIA") }
            if (computer.isPaired) {
                OutlinedButton(onClick = { showStats = true }, modifier = Modifier.weight(1f)) { Text("STATYSTYKI") }
            }
        }
        OutlinedButton(onClick = { checkTag = true }, modifier = Modifier.fillMaxWidth()) {
            Text("SPRAWDŹ CHIP NFC")
        }
        if (computer.isPaired) {
            OutlinedButton(onClick = { showHistory = true; vm.loadHistory() }, modifier = Modifier.fillMaxWidth()) {
                Text("HISTORIA URUCHOMIEŃ")
            }
        }
        OutlinedButton(onClick = { vm.checkUpdate(manual = true) }, modifier = Modifier.fillMaxWidth()) {
            Text("Sprawdź aktualizację aplikacji (v${BuildConfig.VERSION_NAME})")
        }

        if (computer.isPaired) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { vm.checkConnection() }, modifier = Modifier.weight(1f)) {
                    Text("Sprawdź połączenie")
                }
                OutlinedButton(onClick = { vm.sync(showResult = true) }, modifier = Modifier.weight(1f)) {
                    Text("Synchronizuj setupy")
                }
            }

            Text("Wake-on-LAN", style = MaterialTheme.typography.titleMedium)
            Text(
                "Przed poleceniem telefon wyśle pakiet budzący, jeśli komputer nie odpowiada. " +
                    "Musi być włączony w BIOS/UEFI i działa zwykle tylko po kablu.",
                style = MaterialTheme.typography.bodySmall,
            )
            OutlinedTextField(
                value = mac,
                onValueChange = { mac = it.take(17) },
                label = { Text("Adres MAC komputera") },
                isError = mac.isNotBlank() && !WakeOnLan.isValidMac(mac),
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Budź komputer przed poleceniem", modifier = Modifier.weight(1f))
                Spacer(Modifier.width(8.dp))
                Switch(
                    checked = computer.wolEnabled,
                    enabled = WakeOnLan.isValidMac(mac),
                    onCheckedChange = { vm.updateWol(it, mac) },
                )
            }
            if (mac != computer.mac && (mac.isBlank() || WakeOnLan.isValidMac(mac))) {
                TextButton(onClick = { vm.updateWol(computer.wolEnabled && mac.isNotBlank(), mac) }) {
                    Text("Zapisz adres MAC")
                }
            }
        }
    }

    if (showStats) {
        StatsDialog(vm, onDismiss = { showStats = false })
    }

    if (checkTag) {
        CheckTagDialog(vm, onDismiss = { checkTag = false })
    }

    if (showHistory) {
        AlertDialog(
            onDismissRequest = { showHistory = false },
            title = { Text("Historia") },
            text = {
                val list = history
                when {
                    list == null -> CircularProgressIndicator()
                    list.isEmpty() -> Text("Brak wpisów.")
                    else -> LazyColumn(Modifier.heightIn(max = 420.dp)) {
                        items(list, key = { it.id }) { e ->
                            val time = SimpleDateFormat("dd.MM HH:mm", Locale("pl")).format(Date((e.time * 1000).toLong()))
                            Column(Modifier.padding(vertical = 6.dp)) {
                                Text(
                                    "${if (e.action == "stop") "KONIEC" else "START"}  ${e.setup}",
                                    style = MaterialTheme.typography.titleSmall,
                                    color = if (e.action == "stop") Neon.Magenta else Neon.Cyan,
                                )
                                Text(
                                    "$time · ${sourceLabel(e.source)} · ${e.stateLabel()}" + if (e.hidden) " · w tle" else "",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = if (e.state == "errors") Neon.Red else MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            HorizontalDivider()
                        }
                    }
                }
            },
            confirmButton = { TextButton(onClick = { showHistory = false }) { Text("Zamknij") } },
        )
    }

    if (manual) {
        var text by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { manual = false },
            title = { Text("Kod parowania") },
            text = {
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it.trim() },
                    label = { Text("nfcstart://pair?...") },
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    val parsed = PairingUri.parse(text)
                    if (parsed == null) vm.showMessage("Nieprawidłowy kod") else vm.pair(parsed)
                    manual = false
                }) { Text("Sparuj") }
            },
            dismissButton = { TextButton(onClick = { manual = false }) { Text("Anuluj") } },
        )
    }
}

private fun sourceLabel(source: String): String = when (source) {
    "nfc" -> "chip NFC"
    "app" -> "aplikacja"
    "tile" -> "kafelek"
    "widget" -> "widżet"
    "cli" -> "komputer"
    else -> source
}
