package io.github.leox1111111.nfcstart.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.child.ChildClient
import io.github.leox1111111.nfcstart.child.ChildComputer
import io.github.leox1111111.nfcstart.child.ChildConfig
import io.github.leox1111111.nfcstart.child.ChildStatus
import io.github.leox1111111.nfcstart.data.Repository
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

private val TIME = Regex("^\\d{1,2}:\\d{2}$")

@Composable
fun ChildScreen(vm: MainViewModel, modifier: Modifier) {
    val context = LocalContext.current
    val repo = remember { Repository.get(context) }
    val scope = rememberCoroutineScope()
    val child by repo.child.collectAsState(initial = ChildComputer())
    var status by remember { mutableStateOf<ChildStatus?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var refresh by remember { mutableStateOf(0) }
    var editing by remember { mutableStateOf(false) }
    var manual by remember { mutableStateOf(false) }
    var blockDialog by remember { mutableStateOf(false) }
    var confirmLogout by remember { mutableStateOf(false) }

    fun pair(c: ChildComputer?) {
        if (c == null) {
            vm.showMessage("To nie jest kod trybu dziecka (sudo child-mode pair)")
            return
        }
        scope.launch {
            runCatching { ChildClient(c).status() }
                .onSuccess { repo.saveChild(c); status = it; error = null; vm.showMessage("Połączono z ${c.name.ifBlank { c.host }}") }
                .onFailure { vm.showMessage("Nie udało się połączyć: ${it.message}") }
        }
    }

    val scanner = rememberLauncherForActivityResult(ScanContract()) { r ->
        r.contents?.let { pair(ChildComputer.parse(it)) }
    }

    fun action(label: String, block: suspend ChildClient.() -> Unit) {
        scope.launch {
            runCatching { ChildClient(child).block() }
                .onSuccess { vm.showMessage(label); refresh++ }
                .onFailure { vm.showMessage("Nie udało się: ${it.message}") }
        }
    }

    LaunchedEffect(child, refresh) {
        while (isActive && child.isPaired) {
            runCatching { ChildClient(child).status() }
                .onSuccess { status = it; error = null }
                .onFailure { error = "Brak połączenia z laptopem (ta sama sieć Wi-Fi?)" }
            delay(15_000)
        }
    }

    if (editing && child.isPaired) {
        ChildSettings(vm, child, onBack = { editing = false; refresh++ })
        return
    }

    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("// PARENTAL", style = MaterialTheme.typography.labelMedium, color = Neon.Magenta)
        Text("DZIECKO", style = MaterialTheme.typography.headlineMedium)

        if (!child.isPaired) {
            Text(
                "Połącz telefon z laptopem, na którym działa tryb dziecka. Na laptopie, z konta administratora:\n" +
                    "sudo child-mode pair\n(albo zainstaluj nowy tryb-dziecka.sh – pokaże kod na końcu).",
                style = MaterialTheme.typography.bodyMedium,
            )
            Button(onClick = {
                scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                    .setPrompt("Kod z: sudo child-mode pair").setBeepEnabled(false).setOrientationLocked(false))
            }, modifier = Modifier.fillMaxWidth()) { Text("POŁĄCZ: SKANUJ KOD QR") }
            OutlinedButton(onClick = { manual = true }, modifier = Modifier.fillMaxWidth()) { Text("WKLEJ KOD RĘCZNIE") }
        } else {
            val s = status
            Card(
                border = BorderStroke(1.dp, Neon.Cyan.copy(alpha = 0.6f)),
                colors = CardDefaults.cardColors(containerColor = Neon.Surface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("${(s?.user ?: child.user).ifBlank { "dziecko" }.uppercase()} @ ${child.name.ifBlank { child.host }}",
                        color = Neon.Cyan, style = MaterialTheme.typography.titleMedium)
                    if (s == null) {
                        Text(error ?: "Wczytuję…", style = MaterialTheme.typography.bodySmall)
                    } else {
                        val (state, color) = when {
                            s.paused -> "TRYB DZIECKA WSTRZYMANY" to Neon.Yellow
                            s.blockUntil != null -> "ZABLOKOWANY DO ${hhmm(s.blockUntil)}" to Neon.Red
                            !s.inHours -> "POZA GODZINAMI" to Neon.Red
                            s.remaining == 0 -> "LIMIT WYKORZYSTANY" to Neon.Red
                            else -> "DZIAŁA" to Neon.Green
                        }
                        Text(state, color = color, style = MaterialTheme.typography.titleSmall)
                        Text(
                            when {
                                s.active -> "Siedzi przy komputerze"
                                s.loggedIn -> "Zalogowany (ekran zablokowany lub w tle)"
                                else -> "Niezalogowany"
                            },
                            style = MaterialTheme.typography.bodySmall,
                        )
                        Text(
                            "Dziś: ${s.usedToday} min" + if (s.dailyLimit > 0)
                                " z ${s.dailyLimit + s.bonusToday}" + (if (s.bonusToday != 0) " (dodatkowe: ${s.bonusToday})" else "") +
                                " · zostało ${s.remaining ?: 0} min" else " · bez limitu",
                        )
                        if (s.week.isNotEmpty()) {
                            Text("7 dni (min): " + s.week.joinToString(" "), style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
                        }
                        s.apps.forEach { a ->
                            Text("${a.name}: ${if (a.allowedNow) "dostępna" else "zablokowana"} (${a.rule})" +
                                if (!a.found) " – nie znaleziono na komputerze" else "",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (a.allowedNow) Neon.Text else Neon.Muted)
                        }
                    }
                }
            }

            Text("DODATKOWY CZAS DZIŚ", style = MaterialTheme.typography.titleSmall, color = Neon.Cyan)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(-15, 15, 30, 60).forEach { m ->
                    OutlinedButton(onClick = { action(if (m > 0) "Dodano $m min" else "Odjęto ${-m} min") { bonus(m) } },
                        modifier = Modifier.weight(1f)) { Text(if (m > 0) "+$m" else "$m") }
                }
            }

            Text("BLOKADA", style = MaterialTheme.typography.titleSmall, color = Neon.Cyan)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Button(onClick = { blockDialog = true }, modifier = Modifier.weight(1f)) { Text("ZABLOKUJ DO…") }
                OutlinedButton(onClick = { action("Odblokowano") { unblock() } }, modifier = Modifier.weight(1f),
                    enabled = s?.blockUntil != null) { Text("ODBLOKUJ") }
            }
            OutlinedButton(onClick = { confirmLogout = true }, modifier = Modifier.fillMaxWidth(),
                border = BorderStroke(1.dp, Neon.Red)) { Text("WYLOGUJ TERAZ", color = Neon.Red) }

            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Tryb dziecka włączony")
                    Text("Wyłączenie zdejmuje wszystkie blokady do ponownego włączenia.",
                        style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
                }
                Switch(checked = s?.paused == false, enabled = s != null,
                    onCheckedChange = { on -> action(if (on) "Tryb dziecka włączony" else "Tryb dziecka wstrzymany") { pause(!on) } })
            }

            Button(onClick = { editing = true }, modifier = Modifier.fillMaxWidth()) { Text("LIMIT, GODZINY, APLIKACJE, STRONY") }
            HorizontalDivider()
            TextButton(onClick = { scope.launch { repo.saveChild(null); status = null } }) {
                Text("Rozłącz ten telefon", color = Neon.Muted)
            }
        }
    }

    if (manual) {
        var text by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { manual = false },
            title = { Text("Kod trybu dziecka") },
            text = { OutlinedTextField(value = text, onValueChange = { text = it.trim() }, label = { Text("nfcstart://child?...") }) },
            confirmButton = { TextButton(onClick = { pair(ChildComputer.parse(text)); manual = false }) { Text("Połącz") } },
            dismissButton = { TextButton(onClick = { manual = false }) { Text("Anuluj") } },
        )
    }

    if (blockDialog) {
        var until by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { blockDialog = false },
            title = { Text("Zablokuj komputer") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Od teraz – wylogowanie w ciągu minuty, logowanie niemożliwe do tej godziny.",
                        style = MaterialTheme.typography.bodySmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf(30 to "30 min", 60 to "1 h", 120 to "2 h").forEach { (m, l) ->
                            OutlinedButton(onClick = { action("Zablokowano na $l") { blockFor(m) }; blockDialog = false },
                                modifier = Modifier.weight(1f)) { Text(l) }
                        }
                    }
                    OutlinedTextField(
                        value = until, onValueChange = { until = it.take(5) },
                        label = { Text("Do godziny, np. 21:30") }, singleLine = true,
                        isError = until.isNotEmpty() && !TIME.matches(until),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                }
            },
            confirmButton = {
                TextButton(enabled = TIME.matches(until), onClick = {
                    action("Zablokowano do $until") { blockUntil(until) }
                    blockDialog = false
                }) { Text("ZABLOKUJ") }
            },
            dismissButton = { TextButton(onClick = { blockDialog = false }) { Text("Anuluj") } },
        )
    }

    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Wylogować teraz?") },
            text = { Text("Niezapisana praca na tamtym komputerze przepadnie.") },
            confirmButton = { TextButton(onClick = { action("Wylogowano") { logout() }; confirmLogout = false }) { Text("WYLOGUJ") } },
            dismissButton = { TextButton(onClick = { confirmLogout = false }) { Text("Anuluj") } },
        )
    }
}

private fun hhmm(ts: Double): String = SimpleDateFormat("HH:mm", Locale("pl")).format(Date((ts * 1000).toLong()))

/** Edycja ustawień: limit, godziny, aplikacje, strony – zapis jednym przyciskiem. */
@Composable
private fun ChildSettings(vm: MainViewModel, child: ChildComputer, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var loaded by remember { mutableStateOf<ChildConfig?>(null) }
    var limit by remember { mutableStateOf(0) }
    var hoursOn by remember { mutableStateOf(false) }
    val hours = remember { mutableStateMapOf<String, Pair<String, String>?>() } // dzień -> (od, do) albo null = bez komputera
    val apps = remember { mutableStateMapOf<String, String>() }
    var family by remember { mutableStateOf(true) }
    val sites = remember { mutableStateListOf<String>() }
    var newApp by remember { mutableStateOf("") }
    var newSite by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }

    LaunchedEffect(child) {
        runCatching { ChildClient(child).config() }
            .onSuccess { c ->
                loaded = c
                limit = c.dailyLimit
                hoursOn = c.hours.isNotEmpty()
                hours.clear()
                c.hours.forEach { (d, r) -> hours[d] = r.split(";").first().trim().takeIf { it.contains("-") }
                    ?.let { it.substringBefore("-") to it.substringAfter("-") } }
                apps.clear(); apps.putAll(c.apps)
                family = c.familyFilter
                sites.clear(); sites.addAll(c.blockedSites)
            }
            .onFailure { vm.showMessage("Nie wczytano ustawień: ${it.message}"); onBack() }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onBack) { Text("< WRÓĆ") }
            Text("USTAWIENIA DZIECKA", style = MaterialTheme.typography.titleLarge, color = Neon.Cyan)
        }
        androidx.activity.compose.BackHandler(onBack = onBack)
        if (loaded == null) {
            Text("Wczytuję…")
            return@Column
        }

        Text("Limit dzienny: " + if (limit == 0) "bez limitu" else "${limit / 60} h ${limit % 60} min",
            style = MaterialTheme.typography.titleSmall)
        Slider(value = limit.toFloat(), onValueChange = { limit = (it / 15).roundToInt() * 15 }, valueRange = 0f..360f, steps = 23)

        HorizontalDivider()
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Godziny korzystania z komputera", Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
            Switch(checked = hoursOn, onCheckedChange = {
                hoursOn = it
                if (it && hours.isEmpty()) {
                    hours["pn-pt"] = "08:00" to "20:00"; hours["sob"] = "09:00" to "21:00"; hours["nd"] = "09:00" to "21:00"
                }
            })
        }
        if (hoursOn) {
            Text("Poza tymi godzinami: wylogowanie i blokada logowania.", style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
            hours.keys.toList().forEach { day ->
                val range = hours[day]
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(day.uppercase(), Modifier.width(56.dp), color = Neon.Magenta)
                    Checkbox(checked = range != null, onCheckedChange = { hours[day] = if (it) "08:00" to "20:00" else null })
                    if (range != null) {
                        TimeField(range.first) { hours[day] = it to range.second }
                        Text(" – ")
                        TimeField(range.second) { hours[day] = range.first to it }
                    } else {
                        Text("bez komputera", color = Neon.Muted)
                    }
                }
            }
        }

        HorizontalDivider()
        Text("Aplikacje", style = MaterialTheme.typography.titleSmall)
        Text("Godziny, np.: pn-pt 15:30-16:30; nd 15:30-19:30", style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
        apps.keys.toList().forEach { name ->
            val rule = apps[name].orEmpty()
            Column {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(name, Modifier.weight(1f), color = Neon.Cyan)
                    TextButton(onClick = { apps.remove(name) }) { Text("USUŃ", color = Neon.Red) }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                    FilterChip(selected = rule == "zawsze", onClick = { apps[name] = "zawsze" }, label = { Text("Zawsze") })
                    FilterChip(selected = rule == "nigdy", onClick = { apps[name] = "nigdy" }, label = { Text("Zablokowana") })
                    FilterChip(selected = rule != "zawsze" && rule != "nigdy",
                        onClick = { if (rule == "zawsze" || rule == "nigdy") apps[name] = "pn-pt 15:00-17:00" }, label = { Text("Godziny") })
                }
                if (rule != "zawsze" && rule != "nigdy") {
                    OutlinedTextField(value = rule, onValueChange = { apps[name] = it }, singleLine = true,
                        label = { Text("Kiedy wolno") }, modifier = Modifier.fillMaxWidth())
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(value = newApp, onValueChange = { newApp = it.lowercase().trim() }, singleLine = true,
                label = { Text("Dodaj aplikację, np. minecraft") }, modifier = Modifier.weight(1f))
            TextButton(enabled = newApp.isNotBlank(), onClick = { apps[newApp] = "nigdy"; newApp = "" }) { Text("DODAJ") }
        }

        HorizontalDivider()
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Filtr rodzinny stron", style = MaterialTheme.typography.titleSmall)
                Text("Blokuje strony dla dorosłych i złośliwe", style = MaterialTheme.typography.bodySmall, color = Neon.Muted)
            }
            Switch(checked = family, onCheckedChange = { family = it })
        }
        Text("Zablokowane strony", style = MaterialTheme.typography.titleSmall)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
            sites.toList().forEach { site ->
                InputChip(selected = false, onClick = { sites.remove(site) }, label = { Text("$site  ×") })
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(value = newSite, onValueChange = { newSite = it.trim() }, singleLine = true,
                label = { Text("Dodaj stronę, np. youtube.com") }, modifier = Modifier.weight(1f))
            TextButton(enabled = newSite.contains('.'), onClick = { if (newSite !in sites) sites.add(newSite); newSite = "" }) { Text("DODAJ") }
        }

        Spacer(Modifier.padding(4.dp))
        Button(
            enabled = !saving,
            onClick = {
                val badTime = hoursOn && hours.values.any { r -> r != null && (!TIME.matches(r.first) || !TIME.matches(r.second)) }
                if (badTime) {
                    vm.showMessage("Godziny w formacie 08:00")
                    return@Button
                }
                saving = true
                val cfg = loaded!!.copy(
                    dailyLimit = limit,
                    hours = if (hoursOn) hours.mapValues { (_, r) -> r?.let { "${it.first}-${it.second}" } ?: "" } else emptyMap(),
                    apps = apps.toMap(),
                    familyFilter = family,
                    blockedSites = sites.toList(),
                )
                scope.launch {
                    runCatching { ChildClient(child).saveConfig(cfg) }
                        .onSuccess { vm.showMessage("Zapisano – działa w ciągu minuty"); onBack() }
                        .onFailure { vm.showMessage("Nie zapisano: ${it.message}") }
                    saving = false
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text(if (saving) "ZAPISUJĘ…" else "ZAPISZ") }
    }
}

@Composable
private fun TimeField(value: String, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = { onChange(it.filter { c -> c.isDigit() || c == ':' }.take(5)) },
        singleLine = true,
        isError = !TIME.matches(value),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        modifier = Modifier.width(92.dp),
    )
}
