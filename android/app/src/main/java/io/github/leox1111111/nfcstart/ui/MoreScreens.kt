package io.github.leox1111111.nfcstart.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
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
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.app.NotificationManagerCompat
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.Themes
import io.github.leox1111111.nfcstart.files.FileSaver
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.net.AgentClient
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull

@Composable
private fun Header(tag: String, title: String, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    Row(verticalAlignment = Alignment.CenterVertically) {
        TextButton(onClick = onBack) { Text("< WRÓĆ") }
        Spacer(Modifier.width(8.dp))
        Column {
            Text(tag, style = MaterialTheme.typography.labelMedium, color = Neon.Magenta)
            Text(title, style = MaterialTheme.typography.headlineSmall, color = Neon.Cyan)
        }
    }
}

private fun human(bytes: Long): String = when {
    bytes >= 1L shl 30 -> "%.1f GB".format(bytes / (1L shl 30).toDouble())
    bytes >= 1L shl 20 -> "%.1f MB".format(bytes / (1L shl 20).toDouble())
    bytes >= 1L shl 10 -> "%.0f kB".format(bytes / 1024.0)
    else -> "$bytes B"
}

private fun JsonObject.num(key: String): Double? = (this[key] as? JsonPrimitive)?.doubleOrNull

// --- stan komputera -------------------------------------------------------------------

@Composable
fun SystemCard(vm: MainViewModel) {
    val computer by vm.computer.collectAsState()
    var data by remember { mutableStateOf<JsonObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(computer) {
        while (isActive && computer.isPaired) {
            runCatching { AgentClient(computer).system() }
                .onSuccess { data = it; error = null }
                .onFailure { error = "brak danych (agent 0.6.0+ i ta sama sieć)" }
            delay(10_000)
        }
    }
    Card(
        border = BorderStroke(1.dp, Neon.Cyan.copy(alpha = 0.5f)),
        colors = CardDefaults.cardColors(containerColor = Neon.Surface),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text("STAN KOMPUTERA", color = Neon.Magenta, style = MaterialTheme.typography.labelMedium)
            val d = data
            if (d == null) {
                Text(error ?: "Wczytuję…", style = MaterialTheme.typography.bodySmall)
                return@Column
            }
            d.num("cpu_percent")?.let { Text("Procesor: ${it.toInt()}%") }
            (d["memory"] as? JsonObject)?.let { m ->
                val used = m.num("used")?.toLong() ?: 0
                val total = m.num("total")?.toLong() ?: 1
                Text("Pamięć: ${human(used)} / ${human(total)} (${used * 100 / total}%)")
            }
            (d["home_disk"] as? JsonObject)?.let { m ->
                Text("Dysk: wolne ${human(m.num("free")?.toLong() ?: 0)} z ${human(m.num("total")?.toLong() ?: 0)}")
            }
            (d["battery"] as? JsonObject)?.let { b ->
                val status = when ((b["status"] as? JsonPrimitive)?.content) {
                    "Charging" -> "ładuje się"
                    "Discharging" -> "na baterii"
                    "Full" -> "pełna"
                    else -> ""
                }
                Text("Bateria: ${b.num("percent")?.toInt()}% $status",
                    color = if ((b.num("percent") ?: 100.0) < 20) Neon.Red else Neon.Text)
            }
            d.num("temperature")?.let { t ->
                Text("Temperatura: ${t.toInt()}°C", color = if (t > 85) Neon.Red else Neon.Text)
            }
            d.num("uptime")?.let { u ->
                val h = (u / 3600).toInt()
                Text("Włączony od: ${h / 24} d ${h % 24} h ${((u % 3600) / 60).toInt()} min",
                    style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

// --- statystyki ----------------------------------------------------------------------

@Composable
fun StatsDialog(vm: MainViewModel, onDismiss: () -> Unit) {
    val computer by vm.computer.collectAsState()
    var days by remember { mutableStateOf(7) }
    var rows by remember { mutableStateOf<List<JsonObject>?>(null) }
    LaunchedEffect(days) {
        rows = null
        rows = runCatching { AgentClient(computer).stats(days)["setups"]!!.jsonArray.map { it.jsonObject } }
            .getOrElse { emptyList() }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Statystyki") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(1 to "Dziś", 7 to "7 dni", 30 to "30 dni").forEach { (d, label) ->
                        FilterChip(selected = days == d, onClick = { days = d }, label = { Text(label) })
                    }
                }
                val r = rows
                when {
                    r == null -> CircularProgressIndicator()
                    r.isEmpty() -> Text("Brak uruchomień w tym czasie.")
                    else -> r.forEach { row ->
                        val name = (row["setup"] as? JsonPrimitive)?.content ?: "?"
                        val runs = row.num("runs")?.toInt() ?: 0
                        val minutes = row.num("minutes")?.toInt() ?: 0
                        Text(name.uppercase(), color = Neon.Cyan, style = MaterialTheme.typography.titleSmall)
                        Text("uruchomień: $runs" + if (minutes > 0) ", czas: ${minutes / 60} h ${minutes % 60} min" else "",
                            style = MaterialTheme.typography.bodySmall)
                    }
                }
                Text("Czas liczony od startu do KONIEC tego setupu.", style = MaterialTheme.typography.bodySmall,
                    color = Neon.Muted)
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Zamknij") } },
    )
}

// --- ustawienia ----------------------------------------------------------------------

@Composable
fun SettingsScreen(vm: MainViewModel, modifier: Modifier, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val setups by vm.setups.collectAsState()
    val notify by vm.notifySettings.collectAsState()
    val triggers by vm.triggers.collectAsState()
    var pickApps by remember { mutableStateOf(false) }

    val exportLauncher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) {
        it?.let(vm::exportSetups)
    }
    val importLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) {
        it?.let(vm::importSetups)
    }
    val btPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}

    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Header("// CONFIG", "USTAWIENIA", onBack)

        Text("Motyw", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Themes.ALL.forEach { p ->
                FilterChip(selected = Neon.palette.id == p.id, onClick = { vm.setTheme(p.id) }, label = { Text(p.label) })
            }
        }

        HorizontalDivider()
        Text("Kopia zapasowa setupów", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { exportLauncher.launch("nfc-start-setupy.json") }, Modifier.weight(1f)) {
                Text("EKSPORT")
            }
            OutlinedButton(onClick = { importLauncher.launch(arrayOf("application/json", "*/*")) }, Modifier.weight(1f)) {
                Text("IMPORT")
            }
        }
        Text("Import dodaje setupy z pliku i podmienia te o tym samym id.", style = MaterialTheme.typography.bodySmall)

        HorizontalDivider()
        Text("Automatyczne uruchamianie", style = MaterialTheme.typography.titleMedium)
        TriggerRow(
            label = "Po połączeniu słuchawek Bluetooth",
            setups = setups.map { it.id to it.name },
            selected = triggers.first,
            onSelect = { id ->
                if (id != null && Build.VERSION.SDK_INT >= 31 &&
                    ContextCompat.checkSelfPermission(context, Manifest.permission.BLUETOOTH_CONNECT) !=
                    PackageManager.PERMISSION_GRANTED
                ) btPermission.launch(Manifest.permission.BLUETOOTH_CONNECT)
                vm.setTriggers(id, triggers.second)
            },
        )
        TriggerRow(
            label = "Po powrocie do domu (telefon łączy się z Wi-Fi, w którym jest komputer; najwyżej raz na 4 h)",
            setups = setups.map { it.id to it.name },
            selected = triggers.second,
            onSelect = { id -> vm.setTriggers(triggers.first, id) },
        )

        HorizontalDivider()
        Text("Powiadomienia z telefonu na komputerze", style = MaterialTheme.typography.titleMedium)
        val granted = NotificationManagerCompat.getEnabledListenerPackages(context).contains(context.packageName)
        if (!granted) {
            Text("Najpierw zezwól NFC Start na dostęp do powiadomień.", style = MaterialTheme.typography.bodySmall,
                color = Neon.Yellow)
            OutlinedButton(onClick = {
                context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }) { Text("OTWÓRZ USTAWIENIA DOSTĘPU") }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Przekazuj powiadomienia", Modifier.weight(1f))
            Switch(checked = notify.first, enabled = granted, onCheckedChange = { vm.setNotify(it, notify.second) })
        }
        OutlinedButton(onClick = { pickApps = true }, modifier = Modifier.fillMaxWidth()) {
            Text("WYBIERZ APLIKACJE (${notify.second.size})")
        }
        Text("Tylko z wybranych aplikacji. Treść idzie tylko do Twojego komputera w sieci domowej.",
            style = MaterialTheme.typography.bodySmall)
    }

    if (pickApps) {
        val pm = context.packageManager
        val apps = remember {
            pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
                .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }
                .distinctBy { it.first }
                .filter { it.first != context.packageName }
                .sortedBy { it.second.lowercase() }
        }
        var chosen by remember { mutableStateOf(notify.second) }
        AlertDialog(
            onDismissRequest = { pickApps = false },
            title = { Text("Aplikacje") },
            text = {
                LazyColumn(Modifier.heightIn(max = 420.dp)) {
                    items(apps, key = { it.first }) { (pkg, label) ->
                        Row(
                            Modifier.fillMaxWidth().clickable {
                                chosen = if (pkg in chosen) chosen - pkg else chosen + pkg
                            },
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Checkbox(checked = pkg in chosen, onCheckedChange = null)
                            Text(label)
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    vm.setNotify(notify.first, chosen)
                    pickApps = false
                }) { Text("Zapisz") }
            },
            dismissButton = { TextButton(onClick = { pickApps = false }) { Text("Anuluj") } },
        )
    }
}

@Composable
private fun TriggerRow(label: String, setups: List<Pair<String, String>>, selected: String?, onSelect: (String?) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Column {
        Text(label, style = MaterialTheme.typography.bodyMedium)
        OutlinedButton(onClick = { open = true }) {
            Text(setups.firstOrNull { it.first == selected }?.second?.let { "Setup: $it" } ?: "Wyłączone")
        }
    }
    if (open) {
        AlertDialog(
            onDismissRequest = { open = false },
            title = { Text("Który setup?") },
            text = {
                Column {
                    TextButton(onClick = { onSelect(null); open = false }) { Text("Wyłączone") }
                    setups.forEach { (id, name) ->
                        TextButton(onClick = { onSelect(id); open = false }) { Text(name) }
                    }
                }
            },
            confirmButton = {},
        )
    }
}

// --- podgląd ekranu na żywo -----------------------------------------------------------

@Composable
fun LiveViewScreen(vm: MainViewModel, modifier: Modifier, onBack: () -> Unit) {
    val computer by vm.computer.collectAsState()
    var image by remember { mutableStateOf<android.graphics.Bitmap?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var interval by remember { mutableStateOf(3) }
    var running by remember { mutableStateOf(true) }
    LaunchedEffect(running, interval) {
        while (isActive && running) {
            runCatching { AgentClient(computer, timeoutSeconds = 10).screenshot(width = 1280) }
                .onSuccess { bytes ->
                    BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.let { image = it }
                    error = null
                }
                .onFailure { error = it.message }
            delay(interval * 1000L)
        }
    }
    Column(modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Header("// LIVE", "PODGLĄD EKRANU", onBack)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            listOf(2, 3, 5, 10).forEach { s ->
                FilterChip(selected = interval == s, onClick = { interval = s }, label = { Text("${s}s") })
            }
            Spacer(Modifier.weight(1f))
            TextButton(onClick = { running = !running }) { Text(if (running) "PAUZA" else "WZNÓW") }
        }
        error?.let { Text(it, color = Neon.Red, style = MaterialTheme.typography.bodySmall) }
        image?.let {
            Image(it.asImageBitmap(), contentDescription = "Ekran komputera", contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxWidth())
        } ?: CircularProgressIndicator()
        Text("Każda klatka to osobny zrzut ekranu. GNOME może przy tym mignąć ekranem.",
            style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
    }
}

// --- aplikacje na komputerze ---------------------------------------------------------

@Composable
fun AppsScreen(vm: MainViewModel, modifier: Modifier, onBack: () -> Unit) {
    val computer by vm.computer.collectAsState()
    val scope = rememberCoroutineScope()
    var running by remember { mutableStateOf<List<AppInfo>?>(null) }
    var all by remember { mutableStateOf<List<AppInfo>?>(null) }
    var query by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    LaunchedEffect(reload) {
        running = runCatching { AgentClient(computer).runningApps() }.getOrElse { emptyList() }
        if (all == null) all = runCatching { AgentClient(computer).apps() }.getOrElse { emptyList() }
    }
    LazyColumn(modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item { Header("// APPS", "APLIKACJE", onBack) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("OTWARTE", color = Neon.Magenta, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                TextButton(onClick = { reload++ }) { Text("ODŚWIEŻ") }
            }
        }
        val r = running
        if (r == null) item { CircularProgressIndicator() }
        else if (r.isEmpty()) item { Text("Brak otwartych aplikacji z menu.", style = MaterialTheme.typography.bodySmall) }
        else items(r, key = { "r-" + it.id }) { app ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(app.name, Modifier.weight(1f))
                OutlinedButton(
                    onClick = {
                        scope.launch {
                            runCatching { AgentClient(computer).closeApp(app.id) }
                                .onSuccess { vm.showMessage("Zamykam ${app.name}") }
                                .onFailure { vm.showMessage("Nie zamknięto: ${it.message}") }
                            delay(1500)
                            reload++
                        }
                    },
                    border = BorderStroke(1.dp, Neon.Red),
                ) { Text("ZAMKNIJ", color = Neon.Red) }
            }
        }
        item {
            Spacer(Modifier.padding(4.dp))
            Text("URUCHOM", color = Neon.Magenta, style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(value = query, onValueChange = { query = it }, label = { Text("Szukaj") },
                singleLine = true, modifier = Modifier.fillMaxWidth())
        }
        val filtered = all.orEmpty().filter { query.isBlank() || it.name.contains(query, true) }.take(60)
        items(filtered, key = { "a-" + it.id }) { app ->
            Text(
                "> " + app.name,
                modifier = Modifier.fillMaxWidth().clickable {
                    scope.launch {
                        runCatching { AgentClient(computer).launch(app.id) }
                            .onSuccess { vm.showMessage("Uruchamiam ${app.name}") }
                            .onFailure { vm.showMessage("Nie uruchomiono: ${it.message}") }
                    }
                }.padding(vertical = 8.dp),
                color = Neon.Cyan,
            )
        }
    }
}

// --- pliki komputera -------------------------------------------------------------------

@Composable
fun FilesScreen(vm: MainViewModel, modifier: Modifier, onBack: () -> Unit) {
    val computer by vm.computer.collectAsState()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var path by remember { mutableStateOf("") }
    var hidden by remember { mutableStateOf(false) }
    var entries by remember { mutableStateOf<List<JsonObject>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(path, hidden) {
        entries = null
        runCatching { AgentClient(computer).listDir(path, hidden) }
            .onSuccess { entries = (it["entries"] as? JsonArray)?.map { e -> e.jsonObject }; error = null }
            .onFailure { error = it.message; entries = emptyList() }
    }
    BackHandler(enabled = path.isNotEmpty()) { path = path.substringBeforeLast('/', "") }
    LazyColumn(modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        item { Header("// FS", "PLIKI KOMPUTERA", onBack) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("~/" + path, color = Neon.Yellow, modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                Text("ukryte ", style = MaterialTheme.typography.bodySmall)
                Switch(checked = hidden, onCheckedChange = { hidden = it })
            }
            if (path.isNotEmpty()) {
                TextButton(onClick = { path = path.substringBeforeLast('/', "") }) { Text(".. (w górę)") }
            }
            error?.let { Text(it, color = Neon.Red) }
        }
        val list = entries
        if (list == null) item { CircularProgressIndicator() }
        else items(list, key = { (it["name"] as JsonPrimitive).content }) { e ->
            val name = e["name"]!!.jsonPrimitive.content
            val isDir = e["dir"]?.jsonPrimitive?.booleanOrNull == true
            val size = e["size"]?.jsonPrimitive?.longOrNull ?: 0
            Row(
                Modifier.fillMaxWidth().clickable {
                    val full = if (path.isEmpty()) name else "$path/$name"
                    if (isDir) {
                        path = full
                    } else {
                        vm.showMessage("Pobieram $name…")
                        scope.launch {
                            val client = AgentClient(computer)
                            runCatching { FileSaver.download(context, client.downloadUrl(full), client.token, name) }
                                .onSuccess { vm.showMessage("Zapisano: Pobrane/NFC Start/$name") }
                                .onFailure { vm.showMessage("Nie pobrano: ${it.message}") }
                        }
                    }
                }.padding(vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(if (isDir) "[DIR] " else "      ", color = Neon.Magenta, style = MaterialTheme.typography.bodySmall)
                Text(name, Modifier.weight(1f), color = if (isDir) Neon.Cyan else Neon.Text)
                if (!isDir) Text(human(size), style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
            }
        }
    }
}

// --- okna na pulpicie -----------------------------------------------------------------

@Composable
fun WindowsScreen(vm: MainViewModel, modifier: Modifier, onBack: () -> Unit) {
    val computer by vm.computer.collectAsState()
    val scope = rememberCoroutineScope()
    var list by remember { mutableStateOf<List<io.github.leox1111111.nfcstart.model.DesktopWindow>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableStateOf(0) }
    LaunchedEffect(reload) {
        runCatching { AgentClient(computer).windows() }
            .onSuccess { list = it; error = null }
            .onFailure { error = it.message; list = emptyList() }
    }
    fun act(id: Long, what: String) {
        scope.launch {
            runCatching { AgentClient(computer).window(id, what) }
                .onFailure { vm.showMessage("Nie udało się: ${it.message}") }
            delay(400)
            reload++
        }
    }
    LazyColumn(modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            Header("// WINDOWS", "OKNA", onBack)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("TYLKO TO = pokaż okno, resztę zminimalizuj", style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.weight(1f))
                TextButton(onClick = { reload++ }) { Text("ODŚWIEŻ") }
            }
            error?.let { Text(it, color = Neon.Yellow, style = MaterialTheme.typography.bodySmall) }
        }
        val l = list
        if (l == null) item { CircularProgressIndicator() }
        else if (l.isEmpty() && error == null) item { Text("Brak otwartych okien.") }
        else items(l, key = { it.id }) { w ->
            Card(
                border = BorderStroke(1.dp, if (w.focused) Neon.Cyan else Neon.Muted.copy(alpha = 0.4f)),
                colors = CardDefaults.cardColors(containerColor = Neon.Surface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(10.dp)) {
                    Text(w.title.ifBlank { w.wmClass }, maxLines = 2,
                        color = if (w.minimized) Neon.Muted else Neon.Text)
                    Text(
                        listOfNotNull(w.wmClass.takeIf { it.isNotBlank() },
                            "zminimalizowane".takeIf { w.minimized }, "aktywne".takeIf { w.focused }).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = Neon.Muted,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        OutlinedButton(onClick = { act(w.id, "only") }, Modifier.weight(1f),
                            border = BorderStroke(1.dp, Neon.Cyan)) { Text("TYLKO TO", style = MaterialTheme.typography.labelSmall) }
                        OutlinedButton(onClick = { act(w.id, "focus") }, Modifier.weight(1f)) {
                            Text("POKAŻ", style = MaterialTheme.typography.labelSmall)
                        }
                        OutlinedButton(onClick = { act(w.id, "minimize") }, Modifier.weight(1f)) {
                            Text("MINIMALIZUJ", style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
            }
        }
    }
}
