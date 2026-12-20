package io.github.leox1111111.nfcstart.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import io.github.leox1111111.nfcstart.MainViewModel

private const val TAB_SETUPS = "setups"
private const val TAB_COMPUTER = "computer"
private const val TAB_PILOT = "pilot"
private const val TAB_CHILD = "child"
private const val NEW_SETUP = "__new__"

@Composable
fun NfcStartApp(vm: MainViewModel) {
    var tab by rememberSaveable { mutableStateOf(TAB_SETUPS) }
    var editing by rememberSaveable { mutableStateOf<String?>(null) }
    val snackbar = remember { SnackbarHostState() }
    val message by vm.message.collectAsState()

    LaunchedEffect(message) {
        message?.let {
            snackbar.showSnackbar(it)
            vm.consumeMessage()
        }
    }

    val editId = editing
    if (editId != null) {
        BackHandler { editing = null }
        EditSetupScreen(
            vm = vm,
            setupId = editId.takeIf { it != NEW_SETUP },
            snackbar = snackbar,
            onClose = { editing = null },
        )
        return
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = tab == TAB_SETUPS,
                    onClick = { tab = TAB_SETUPS },
                    icon = { Icon(Icons.Filled.List, contentDescription = null) },
                    label = { Text("Setupy") },
                )
                NavigationBarItem(
                    selected = tab == TAB_PILOT,
                    onClick = { tab = TAB_PILOT },
                    icon = { Icon(Icons.Filled.PlayArrow, contentDescription = null) },
                    label = { Text("Pilot") },
                )
                NavigationBarItem(
                    selected = tab == TAB_CHILD,
                    onClick = { tab = TAB_CHILD },
                    icon = { Icon(Icons.Filled.Face, contentDescription = null) },
                    label = { Text("Dziecko") },
                )
                NavigationBarItem(
                    selected = tab == TAB_COMPUTER,
                    onClick = { tab = TAB_COMPUTER },
                    icon = { Icon(Icons.Filled.Settings, contentDescription = null) },
                    label = { Text("Komputer") },
                )
            }
        },
    ) { padding ->
        val modifier = Modifier.padding(padding)
        when (tab) {
            TAB_COMPUTER -> ComputerScreen(vm, modifier)
            TAB_PILOT -> PilotScreen(vm, modifier)
            TAB_CHILD -> ChildScreen(vm, modifier)
            else -> SetupsScreen(
                vm = vm,
                modifier = modifier,
                onEdit = { editing = it },
                onAdd = { editing = NEW_SETUP },
            )
        }
    }
}
