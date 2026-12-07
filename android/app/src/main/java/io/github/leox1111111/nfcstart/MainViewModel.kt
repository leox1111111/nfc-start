package io.github.leox1111111.nfcstart

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.model.AgentStatus
import io.github.leox1111111.nfcstart.model.AppInfo
import io.github.leox1111111.nfcstart.model.Computer
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.net.AgentClient
import io.github.leox1111111.nfcstart.auto.TriggerWorker
import io.github.leox1111111.nfcstart.data.AppJson
import io.github.leox1111111.nfcstart.model.SetupList
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import io.github.leox1111111.nfcstart.model.AudioOutput
import io.github.leox1111111.nfcstart.model.HistoryEntry
import io.github.leox1111111.nfcstart.model.MusicInfo
import io.github.leox1111111.nfcstart.net.AgentRejected
import io.github.leox1111111.nfcstart.net.UpdateChecker
import io.github.leox1111111.nfcstart.net.UpdateInfo
import io.github.leox1111111.nfcstart.work.RunSetupWorker
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

sealed interface Connection {
    data object Unknown : Connection
    data object NotPaired : Connection
    data object Checking : Connection
    data class Ok(val status: AgentStatus) : Connection
    data class Error(val message: String) : Connection
}

sealed interface AppsState {
    data object Idle : AppsState
    data object Loading : AppsState
    data class Loaded(val apps: List<AppInfo>) : AppsState
    data class Error(val message: String) : AppsState
}

class MainViewModel(app: Application) : AndroidViewModel(app) {
    private val repo = Repository.get(app)

    val setups: StateFlow<List<Setup>> =
        repo.setups.stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val computer: StateFlow<Computer> =
        repo.computer.stateIn(viewModelScope, SharingStarted.Eagerly, Computer())

    private val _connection = MutableStateFlow<Connection>(Connection.Unknown)
    val connection = _connection.asStateFlow()

    private val _apps = MutableStateFlow<AppsState>(AppsState.Idle)
    val apps = _apps.asStateFlow()

    private val _audioOutputs = MutableStateFlow<List<AudioOutput>?>(null)
    val audioOutputs = _audioOutputs.asStateFlow()

    private val _music = MutableStateFlow<MusicInfo?>(null)
    val music = _music.asStateFlow()

    private val _update = MutableStateFlow<UpdateInfo?>(null)
    val update = _update.asStateFlow()
    private var lastUpdateCheck = 0L

    val quickSetupId: StateFlow<String?> =
        repo.quickSetupId.stateIn(viewModelScope, SharingStarted.Eagerly, null)

    private val _history = MutableStateFlow<List<HistoryEntry>?>(null)
    val history = _history.asStateFlow()

    val notifySettings: StateFlow<Pair<Boolean, Set<String>>> =
        repo.notifySettings.stateIn(viewModelScope, SharingStarted.Eagerly, false to emptySet())
    val triggers: StateFlow<Pair<String?, String?>> =
        repo.triggers.stateIn(viewModelScope, SharingStarted.Eagerly, null to null)

    fun setTheme(id: String) {
        viewModelScope.launch { repo.setTheme(id) }
    }

    fun setNotify(on: Boolean, packages: Set<String>) {
        viewModelScope.launch { repo.setNotify(on, packages) }
    }

    fun setTriggers(bt: String?, home: String?) {
        viewModelScope.launch {
            repo.setTriggers(bt, home)
            TriggerWorker.registerHomeNetwork(getApplication(), home != null)
        }
    }

    fun exportSetups(uri: android.net.Uri) {
        viewModelScope.launch {
            runCatching {
                val json = AppJson.encodeToString(SetupList.serializer(), SetupList(setups = repo.currentSetups()))
                withContext(Dispatchers.IO) {
                    getApplication<Application>().contentResolver.openOutputStream(uri)!!.use { it.write(json.toByteArray()) }
                }
            }.onSuccess { _message.value = "Zapisano kopię setupów" }
                .onFailure { _message.value = "Nie zapisano kopii: ${it.message}" }
        }
    }

    fun importSetups(uri: android.net.Uri) {
        viewModelScope.launch {
            runCatching {
                val text = withContext(Dispatchers.IO) {
                    getApplication<Application>().contentResolver.openInputStream(uri)!!.use { it.readBytes().decodeToString() }
                }
                val incoming = AppJson.decodeFromString(SetupList.serializer(), text).setups
                val merged = repo.currentSetups().filterNot { s -> incoming.any { it.id == s.id } } + incoming
                repo.saveSetups(merged)
                sync()
                incoming.size
            }.onSuccess { _message.value = "Wczytano setupy: $it" }
                .onFailure { _message.value = "To nie jest plik kopii NFC Start" }
        }
    }

    fun setQuickSetup(setup: Setup) {
        viewModelScope.launch {
            repo.setQuickSetup(setup.id)
            _message.value = "Kafelek uruchomi: ${setup.name}. Dodaj go: rozwiń szybkie ustawienia → ołówek."
        }
    }

    fun loadHistory() {
        viewModelScope.launch {
            _history.value = null
            val c = repo.currentComputer()
            _history.value = runCatching { AgentClient(c).history() }.getOrElse {
                _message.value = "Nie pobrano historii: ${errorText(it)}"
                emptyList()
            }
        }
    }

    private val _message = MutableStateFlow<String?>(null)
    val message = _message.asStateFlow()

    fun consumeMessage() {
        _message.value = null
    }

    private fun errorText(e: Throwable): String = when (e) {
        is AgentRejected -> if (e.code == 401) "Zły token – sparuj ponownie" else (e.message ?: "Błąd")
        else -> "Brak połączenia z komputerem (${e.javaClass.simpleName})"
    }

    fun checkConnection() {
        viewModelScope.launch {
            val c = repo.currentComputer()
            if (!c.isPaired) {
                _connection.value = Connection.NotPaired
                return@launch
            }
            _connection.value = Connection.Checking
            _connection.value = runCatching { AgentClient(c).status() }
                .fold({ Connection.Ok(it) }, { Connection.Error(errorText(it)) })
        }
    }

    fun loadApps() {
        viewModelScope.launch {
            val c = repo.currentComputer()
            if (!c.isPaired) {
                _apps.value = AppsState.Error("Najpierw sparuj komputer")
                return@launch
            }
            _apps.value = AppsState.Loading
            _apps.value = runCatching { AgentClient(c).apps() }
                .fold({ AppsState.Loaded(it) }, { AppsState.Error(errorText(it)) })
        }
    }

    /** Wysyła wszystkie setupy do komputera (telefon jest źródłem prawdy). */
    fun sync(showResult: Boolean = false) {
        viewModelScope.launch {
            val c = repo.currentComputer()
            if (!c.isPaired) return@launch
            runCatching { AgentClient(c).putSetups(repo.currentSetups()) }
                .onSuccess { if (showResult) _message.value = "Zsynchronizowano setupy" }
                .onFailure { if (showResult) _message.value = "Synchronizacja nieudana: ${errorText(it)}" }
        }
    }

    fun saveSetup(setup: Setup) {
        viewModelScope.launch {
            repo.upsert(setup)
            sync()
        }
    }

    fun deleteSetup(id: String) {
        viewModelScope.launch {
            repo.delete(id)
            sync()
        }
    }

    /** Zapis musi się zakończyć, zanim worker odczyta setup z DataStore. */
    fun saveAndRun(setup: Setup) {
        viewModelScope.launch {
            repo.upsert(setup)
            sync()
            runSetup(setup)
        }
    }

    fun runSetup(setup: Setup) {
        RunSetupWorker.enqueue(getApplication(), setup.id, "app")
        _message.value = "Wysyłam „${setup.name}”…"
    }

    /** Koniec pracy: agent zamyka aplikacje i muzykę z setupu. */
    fun stopSetup(setup: Setup) {
        RunSetupWorker.enqueue(getApplication(), setup.id, "app", RunSetupWorker.ACTION_STOP)
        _message.value = "Koniec pracy: „${setup.name}”…"
    }

    fun loadAudioOutputs() {
        viewModelScope.launch {
            val c = repo.currentComputer()
            _audioOutputs.value = runCatching { AgentClient(c).audioOutputs() }.getOrElse {
                _message.value = "Nie pobrano wyjść audio: ${errorText(it)}"
                emptyList()
            }
        }
    }

    fun loadMusic() {
        viewModelScope.launch {
            val c = repo.currentComputer()
            _music.value = runCatching { AgentClient(c).music() }.getOrElse {
                _message.value = "Nie pobrano playlist: ${errorText(it)}"
                MusicInfo()
            }
        }
    }

    /** Sprawdza nowszą wersję aplikacji na GitHubie (automatycznie najwyżej raz na 6 h). */
    fun checkUpdate(manual: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!manual && now - lastUpdateCheck < 6 * 3600_000L) return
        lastUpdateCheck = now
        viewModelScope.launch {
            runCatching { UpdateChecker.check(BuildConfig.VERSION_NAME) }
                .onSuccess {
                    _update.value = it
                    if (manual && it == null) _message.value = "Masz najnowszą wersję (${BuildConfig.VERSION_NAME})"
                }
                .onFailure { if (manual) _message.value = "Nie sprawdzono aktualizacji: ${it.message}" }
        }
    }

    /** Po sparowaniu: jeśli telefon nie ma setupów, a komputer ma – pobierz je; inaczej wyślij. */
    fun pair(c: Computer) {
        viewModelScope.launch {
            val old = repo.currentComputer()
            // MAC z kodu QR wypełnia pole; włączenie Wake-on-LAN zostaje wyborem użytkownika.
            repo.saveComputer(c.copy(wolEnabled = old.wolEnabled, mac = c.mac.ifBlank { old.mac }))
            _connection.value = Connection.Checking
            val client = AgentClient(c)
            try {
                val status = client.status()
                val local = repo.currentSetups()
                val remote = client.getSetups().setups
                if (local.isEmpty() && remote.isNotEmpty()) {
                    repo.saveSetups(remote)
                    _message.value = "Sparowano. Pobrano setupy z komputera: ${remote.size}"
                } else {
                    client.putSetups(local)
                    _message.value = "Sparowano z ${status.hostname.ifBlank { c.host }}"
                }
                _connection.value = Connection.Ok(status)
            } catch (e: Exception) {
                _connection.value = Connection.Error(errorText(e))
                _message.value = "Zapisano dane komputera, ale nie udało się połączyć"
            }
        }
    }

    fun updateWol(enabled: Boolean, mac: String) {
        viewModelScope.launch {
            repo.saveComputer(repo.currentComputer().copy(wolEnabled = enabled, mac = mac.trim()))
        }
    }

    fun showMessage(text: String) {
        _message.value = text
    }
}
