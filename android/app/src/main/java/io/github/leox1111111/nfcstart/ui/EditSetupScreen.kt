package io.github.leox1111111.nfcstart.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.model.Step
import io.github.leox1111111.nfcstart.model.StepKind
import kotlin.math.roundToInt
import sh.calvin.reorderable.ReorderableItem
import sh.calvin.reorderable.rememberReorderableLazyListState
import java.util.concurrent.atomic.AtomicLong

private val keyCounter = AtomicLong()

/** Krok w edytorze: stały klucz do przeciągania + pola tekstowe. */
private class EditableStep(step: Step) {
    val key: Long = keyCounter.incrementAndGet()
    val kind = step.kind
    val appId = step.appId
    val appName = step.appName
    var arg by mutableStateOf(step.arg)
    var delay by mutableStateOf(if (step.delay == 0.0) "" else formatDelay(step.delay))
    var shuffle by mutableStateOf(step.shuffle)

    val title: String get() = if (kind == StepKind.APP) appName.ifBlank { appId } else StepKind.label(kind)

    fun toStep(): Step = Step(
        kind = kind,
        appId = appId,
        appName = appName,
        arg = arg.trim(),
        delay = (delay.replace(',', '.').toDoubleOrNull() ?: 0.0).coerceIn(0.0, 600.0),
        shuffle = kind == StepKind.MUSIC && shuffle,
    )
}

/** Krok wymaga wartości, której brak zablokowałby zapis na komputerze. */
private fun EditableStep.missingValue(): Boolean = when (kind) {
    StepKind.OPEN_FOLDER, StepKind.OPEN_FILE, StepKind.WALLPAPER, StepKind.AUDIO_OUTPUT, StepKind.MUSIC ->
        arg.isBlank()
    else -> false
}

@Composable
private fun DelayField(step: EditableStep, modifier: Modifier = Modifier) {
    OutlinedTextField(
        value = step.delay,
        onValueChange = { v -> step.delay = v.filter { it.isDigit() || it == '.' || it == ',' }.take(5) },
        label = { Text("Czekaj s") },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        modifier = modifier.width(100.dp),
    )
}

@Composable
private fun StepBody(step: EditableStep, onPick: () -> Unit) {
    when (step.kind) {
        StepKind.APP -> Row {
            OutlinedTextField(
                value = step.arg,
                onValueChange = { v -> step.arg = v.take(2048).let { if (it.lines().size > 20) step.arg else it } },
                label = { Text("Adres (kilka – każdy w nowej linii)") },
                singleLine = false,
                maxLines = 6,
                modifier = Modifier.weight(1f),
            )
            Spacer(Modifier.width(8.dp))
            DelayField(step)
        }
        StepKind.OPEN_FOLDER, StepKind.OPEN_FILE, StepKind.WALLPAPER -> Row {
            OutlinedTextField(
                value = step.arg,
                onValueChange = { step.arg = it.replace("\n", "").take(2048) },
                label = {
                    Text(
                        when (step.kind) {
                            StepKind.OPEN_FOLDER -> "Folder, np. ~/Projekty"
                            StepKind.WALLPAPER -> "Obraz, np. ~/Obrazy/tlo.jpg"
                            else -> "Plik, np. ~/Dokumenty/plan.pdf"
                        },
                    )
                },
                isError = step.arg.isBlank(),
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
            Spacer(Modifier.width(8.dp))
            DelayField(step)
        }
        StepKind.VOLUME, StepKind.BRIGHTNESS -> Row(verticalAlignment = Alignment.CenterVertically) {
            val value = step.arg.toIntOrNull()?.coerceIn(0, 100) ?: 50
            Slider(
                value = value.toFloat(),
                onValueChange = { step.arg = it.roundToInt().toString() },
                valueRange = 0f..100f,
                modifier = Modifier.weight(1f),
            )
            Text("$value%", modifier = Modifier.width(52.dp), color = Neon.Yellow)
            DelayField(step)
        }
        StepKind.THEME -> Row(verticalAlignment = Alignment.CenterVertically) {
            FilterChip(selected = step.arg == "dark", onClick = { step.arg = "dark" }, label = { Text("Ciemny") })
            Spacer(Modifier.width(8.dp))
            FilterChip(selected = step.arg == "light", onClick = { step.arg = "light" }, label = { Text("Jasny") })
            Spacer(Modifier.weight(1f))
            DelayField(step)
        }
        StepKind.AUDIO_OUTPUT, StepKind.MUSIC -> Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = step.arg,
                    onValueChange = { step.arg = it.replace("\n", "").take(200) },
                    label = { Text(if (step.kind == StepKind.MUSIC) "Playlista" else "Wyjście audio") },
                    isError = step.arg.isBlank(),
                    singleLine = true,
                    modifier = Modifier.weight(1f),
                )
                TextButton(onClick = onPick) { Text("WYBIERZ") }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (step.kind == StepKind.MUSIC) {
                    Switch(checked = step.shuffle, onCheckedChange = { step.shuffle = it })
                    Text("  Losowo", modifier = Modifier.weight(1f))
                } else {
                    Spacer(Modifier.weight(1f))
                }
                DelayField(step)
            }
        }
        else -> Row {
            Spacer(Modifier.weight(1f))
            DelayField(step)
        }
    }
}

private fun formatDelay(d: Double): String = if (d % 1.0 == 0.0) d.toLong().toString() else d.toString()

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EditSetupScreen(
    vm: MainViewModel,
    setupId: String?,
    snackbar: SnackbarHostState,
    onClose: () -> Unit,
) {
    val original = remember(setupId) { setupId?.let { id -> vm.setups.value.firstOrNull { it.id == id } } }
    val id = rememberSaveable { original?.id ?: Setup.newId() }
    var name by rememberSaveable { mutableStateOf(original?.name.orEmpty()) }
    var locked by rememberSaveable { mutableStateOf(original?.locked ?: Setup.LOCKED_WAIT) }
    var focus by rememberSaveable { mutableStateOf(original?.focus.orEmpty()) }
    val steps = remember { mutableStateListOf<EditableStep>().apply { original?.steps?.forEach { add(EditableStep(it)) } } }
    var saved by remember { mutableStateOf(original != null) }
    var showPicker by remember { mutableStateOf(false) }
    var showActions by remember { mutableStateOf(false) }
    var picking by remember { mutableStateOf<EditableStep?>(null) }
    var showWrite by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }

    fun current() = Setup(
        id = id, name = name.trim(), steps = steps.map { it.toStep() }, locked = locked,
        focus = focus.takeIf { f -> steps.any { it.kind == StepKind.APP && it.appId == f } }.orEmpty(),
    )

    fun save(): Boolean {
        if (name.isBlank()) {
            vm.showMessage("Podaj nazwę setupu")
            return false
        }
        steps.firstOrNull { it.missingValue() }?.let {
            vm.showMessage("Uzupełnij krok: ${it.title}")
            return false
        }
        vm.saveSetup(current())
        saved = true
        return true
    }

    fun closeWithSave() {
        if (name.isBlank() && steps.isEmpty()) onClose() else if (save()) onClose()
    }

    BackHandler { closeWithSave() }

    val listState = rememberLazyListState()
    val reorderState = rememberReorderableLazyListState(listState) { from, to ->
        val fromIdx = steps.indexOfFirst { it.key == from.key }
        val toIdx = steps.indexOfFirst { it.key == to.key }
        if (fromIdx >= 0 && toIdx >= 0) steps.add(toIdx, steps.removeAt(fromIdx))
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text(if (original == null) "Nowy setup" else "Edycja setupu") },
                navigationIcon = {
                    IconButton(onClick = { closeWithSave() }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Zapisz i wróć")
                    }
                },
                actions = {
                    TextButton(onClick = { if (save()) vm.showMessage("Zapisano") }) { Text("Zapisz") }
                },
            )
        },
    ) { padding ->
        LazyColumn(
            state = listState,
            modifier = Modifier.padding(padding).fillMaxSize(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item(key = "header") {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it.take(100) },
                    label = { Text("Nazwa setupu") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(12.dp))
                Text("Gdy ekran komputera jest zablokowany", style = MaterialTheme.typography.titleMedium)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FilterChip(
                        selected = locked == Setup.LOCKED_WAIT,
                        onClick = { locked = Setup.LOCKED_WAIT },
                        label = { Text("Czekaj") },
                    )
                    FilterChip(
                        selected = locked == Setup.LOCKED_RUN,
                        onClick = { locked = Setup.LOCKED_RUN },
                        label = { Text("W tle") },
                    )
                    FilterChip(
                        selected = locked == Setup.LOCKED_UNLOCK,
                        onClick = { locked = Setup.LOCKED_UNLOCK },
                        label = { Text("Odblokuj") },
                    )
                }
                Text(
                    when (locked) {
                        Setup.LOCKED_RUN -> "Aplikacje otworzą się za ekranem blokady. Komputer zostaje zablokowany – " +
                            "nikt bez hasła nie wejdzie."
                        Setup.LOCKED_UNLOCK -> "Komputer odblokuje się na czas setupu i zablokuje kilka sekund po nim. " +
                            "W tym czasie każdy przy komputerze ma do niego dostęp."
                        else -> "Setup ruszy dopiero po odblokowaniu komputera hasłem."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = if (locked == Setup.LOCKED_UNLOCK) Neon.Yellow else MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(12.dp))
                Text("Na wierzchu po uruchomieniu", style = MaterialTheme.typography.titleMedium)
                val appSteps = steps.filter { it.kind == StepKind.APP }.distinctBy { it.appId }
                Row(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                ) {
                    FilterChip(selected = focus.isEmpty(), onClick = { focus = "" }, label = { Text("Bez zmian") })
                    appSteps.forEach { s ->
                        FilterChip(selected = focus == s.appId, onClick = { focus = s.appId }, label = { Text(s.title) })
                    }
                }
                Text(
                    if (focus.isEmpty()) "Okna zostają tak, jak je ułożył system."
                    else "Ta aplikacja zostanie na ekranie, pozostałe okna zminimalizują się. " +
                        "Na komputerze potrzebne rozszerzenie GNOME „NFC Start – okna” (instaluje się samo, " +
                        "działa po ponownym zalogowaniu).",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(12.dp))
                Text("Kroki (przeciągnij za ≡, żeby zmienić kolejność)", style = MaterialTheme.typography.titleMedium)
            }
            items(steps, key = { it.key }) { step ->
                ReorderableItem(reorderState, key = step.key) { isDragging ->
                    val elevation = if (isDragging) 8.dp else 1.dp
                    Card(
                        elevation = CardDefaults.cardElevation(defaultElevation = elevation),
                        border = BorderStroke(1.dp, if (isDragging) Neon.Magenta else Neon.Cyan.copy(alpha = 0.5f)),
                        colors = CardDefaults.cardColors(containerColor = Neon.Surface),
                    ) {
                        Column(Modifier.padding(12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                IconButton(onClick = {}, modifier = Modifier.draggableHandle()) {
                                    Text("≡", style = MaterialTheme.typography.headlineSmall, color = Neon.Magenta)
                                }
                                Column(Modifier.weight(1f)) {
                                    Text(step.title, style = MaterialTheme.typography.titleMedium)
                                    if (step.kind == StepKind.APP) {
                                        Text(step.appId, style = MaterialTheme.typography.bodySmall)
                                    }
                                }
                                IconButton(onClick = { steps.remove(step) }) {
                                    Icon(Icons.Filled.Delete, contentDescription = "Usuń krok")
                                }
                            }
                            StepBody(step, onPick = { picking = step })
                        }
                    }
                }
            }
            item(key = "footer") {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { showPicker = true }, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Filled.Add, contentDescription = null)
                            Text("Aplikacja")
                        }
                        OutlinedButton(onClick = { showActions = true }, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Filled.Add, contentDescription = null)
                            Text("Akcja")
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    Button(
                        onClick = {
                            if (name.isBlank()) vm.showMessage("Podaj nazwę setupu")
                            else if (steps.any { it.missingValue() }) vm.showMessage("Uzupełnij puste kroki")
                            else { saved = true; vm.saveAndRun(current()) }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Icon(Icons.Filled.PlayArrow, contentDescription = null)
                        Text("Zapisz i uruchom")
                    }
                    FilledTonalButton(
                        onClick = { if (save()) showWrite = true },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Zapisz ten setup na chipie NFC") }
                    TextButton(
                        onClick = { if (save()) vm.setQuickSetup(current()) },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Ustaw na kafelek w szybkich ustawieniach") }
                    if (saved) {
                        TextButton(onClick = { confirmDelete = true }, modifier = Modifier.fillMaxWidth()) {
                            Text("Usuń setup", color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }
        }
    }

    if (showPicker) {
        AppPickerDialog(
            vm = vm,
            onDismiss = { showPicker = false },
            onPick = { app: AppInfo ->
                steps.add(EditableStep(Step(appId = app.id, appName = app.name)))
                showPicker = false
            },
        )
    }
    if (showActions) {
        AlertDialog(
            onDismissRequest = { showActions = false },
            title = { Text("Dodaj akcję") },
            text = {
                LazyColumn {
                    items(StepKind.ACTIONS, key = { it.first }) { (kind, label) ->
                        TextButton(
                            onClick = {
                                val added = EditableStep(Step(kind = kind, arg = StepKind.defaultArg(kind)))
                                steps.add(added)
                                showActions = false
                                if (kind == StepKind.MUSIC || kind == StepKind.AUDIO_OUTPUT) picking = added
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) { Text(label, modifier = Modifier.fillMaxWidth()) }
                    }
                }
            },
            confirmButton = {},
            dismissButton = { TextButton(onClick = { showActions = false }) { Text("Anuluj") } },
        )
    }
    picking?.let { target ->
        ValuePickerDialog(
            vm = vm,
            music = target.kind == StepKind.MUSIC,
            onDismiss = { picking = null },
            onPick = {
                target.arg = it
                picking = null
            },
        )
    }
    if (showWrite) {
        WriteTagDialog(setupId = id, setupName = name, onDismiss = { showWrite = false })
    }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Usunąć „$name”?") },
            text = { Text("Chipy z tym setupem przestaną działać.") },
            confirmButton = {
                TextButton(onClick = {
                    vm.deleteSetup(id)
                    confirmDelete = false
                    onClose()
                }) { Text("Usuń") }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Anuluj") } },
        )
    }
}
