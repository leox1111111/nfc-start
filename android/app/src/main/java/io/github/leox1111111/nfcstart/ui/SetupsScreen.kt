package io.github.leox1111111.nfcstart.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.rememberCoroutineScope
import androidx.core.content.ContextCompat
import io.github.leox1111111.nfcstart.files.FileSender
import kotlinx.coroutines.launch
import android.net.Uri
import io.github.leox1111111.nfcstart.model.StepKind
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.leox1111111.nfcstart.Connection
import io.github.leox1111111.nfcstart.MainViewModel
import io.github.leox1111111.nfcstart.Neon

@Composable
fun SetupsScreen(
    vm: MainViewModel,
    modifier: Modifier,
    onEdit: (String) -> Unit,
    onAdd: () -> Unit,
) {
    val setups by vm.setups.collectAsState()
    val connection by vm.connection.collectAsState()
    val update by vm.update.collectAsState()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        if (!vm.computer.value.isPaired) {
            vm.showMessage("Najpierw sparuj komputer")
            return@rememberLauncherForActivityResult
        }
        vm.showMessage("Przygotowuję ${uris.size} plik(i)…")
        scope.launch {
            runCatching { FileSender.stageAndSend(context, uris) }
                .onSuccess { vm.showMessage("Wysyłam na komputer: $it plik(i) – postęp w powiadomieniu") }
                .onFailure { vm.showMessage("Nie odczytano pliku: ${it.message}") }
        }
    }
    val askNotifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        pickFiles.launch(arrayOf("*/*"))
    }

    Box(modifier.fillMaxSize()) {
        LazyColumn(
            contentPadding = PaddingValues(16.dp, 16.dp, 16.dp, 96.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Text("// NFC_START", style = MaterialTheme.typography.labelMedium, color = Neon.Magenta)
                Text("SETUPY", style = MaterialTheme.typography.headlineMedium)
                Text(
                    when (val c = connection) {
                        is Connection.Ok -> "Komputer: ${c.status.hostname} – połączono"
                        is Connection.Error -> "Komputer: brak połączenia"
                        Connection.NotPaired -> "Komputer: niesparowany (zakładka Komputer)"
                        else -> "Komputer: sprawdzam…"
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            item {
                OutlinedButton(
                    onClick = {
                        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(
                                context, Manifest.permission.POST_NOTIFICATIONS,
                            ) != PackageManager.PERMISSION_GRANTED
                        ) {
                            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                        } else {
                            pickFiles.launch(arrayOf("*/*"))
                        }
                    },
                    border = BorderStroke(1.dp, Neon.Cyan),
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("WYŚLIJ PLIKI NA KOMPUTER") }
            }
            update?.let { u ->
                item {
                    Card(
                        border = BorderStroke(1.dp, Neon.Yellow),
                        colors = CardDefaults.cardColors(containerColor = Neon.Surface),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text("AKTUALIZACJA ${u.version}", color = Neon.Yellow, style = MaterialTheme.typography.titleMedium)
                                Text("Pobierz APK i zainstaluj. Setupy zostają.", style = MaterialTheme.typography.bodySmall)
                            }
                            Button(onClick = {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(u.apkUrl)))
                            }) { Text("POBIERZ") }
                        }
                    }
                }
            }
            if (setups.isEmpty()) {
                item {
                    Text(
                        "Nie masz jeszcze setupów. Dodaj pierwszy – np. „Praca”: Firefox, VS Code, Terminal.",
                        modifier = Modifier.padding(top = 24.dp),
                    )
                }
            }
            items(setups, key = { it.id }) { setup ->
                Card(
                    modifier = Modifier.fillMaxWidth().clickable { onEdit(setup.id) },
                    border = BorderStroke(1.dp, Neon.Cyan.copy(alpha = 0.6f)),
                    colors = CardDefaults.cardColors(containerColor = Neon.Surface),
                ) {
                    Row(
                        Modifier.padding(16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(setup.name.uppercase(), style = MaterialTheme.typography.titleLarge, color = Neon.Cyan)
                            Text(
                                if (setup.steps.isEmpty()) "brak kroków"
                                else setup.steps.joinToString(", ") { it.label() },
                                style = MaterialTheme.typography.bodyMedium,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Spacer(Modifier.width(12.dp))
                        Column(horizontalAlignment = Alignment.End) {
                            Button(onClick = { vm.runSetup(setup) }) {
                                Icon(Icons.Filled.PlayArrow, contentDescription = null)
                                Text("RUN")
                            }
                            if (setup.steps.any { StepKind.closable(it.kind) }) {
                                OutlinedButton(
                                    onClick = { vm.stopSetup(setup) },
                                    border = BorderStroke(1.dp, Neon.Magenta),
                                ) { Text("KONIEC", color = Neon.Magenta) }
                            }
                        }
                    }
                }
            }
        }
        ExtendedFloatingActionButton(
            onClick = onAdd,
            icon = { Icon(Icons.Filled.Add, contentDescription = null) },
            text = { Text("DODAJ SETUP") },
            containerColor = Neon.Magenta,
            contentColor = Neon.Background,
            modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp),
        )
    }
}
