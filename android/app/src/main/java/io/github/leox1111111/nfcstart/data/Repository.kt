package io.github.leox1111111.nfcstart.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringSetPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import io.github.leox1111111.nfcstart.model.Computer
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.shortcuts.SetupsWidget
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.Json

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "nfcstart")

val AppJson = Json {
    ignoreUnknownKeys = true
    encodeDefaults = true
}

/** Setupy i dane komputera trzymane lokalnie (DataStore). */
class Repository(context: Context) {
    private val appContext = context.applicationContext
    private val store = appContext.dataStore

    private object Keys {
        val SETUPS = stringPreferencesKey("setups_json")
        val HOST = stringPreferencesKey("host")
        val PORT = intPreferencesKey("port")
        val TOKEN = stringPreferencesKey("token")
        val NAME = stringPreferencesKey("name")
        val MAC = stringPreferencesKey("mac")
        val WOL = booleanPreferencesKey("wol")
        val QUICK = stringPreferencesKey("quick_setup")
        val THEME = stringPreferencesKey("theme")
        val NOTIFY_ON = booleanPreferencesKey("notify_on")
        val NOTIFY_PKGS = stringSetPreferencesKey("notify_pkgs")
        val TRIGGER_BT = stringPreferencesKey("trigger_bt")
        val TRIGGER_HOME = stringPreferencesKey("trigger_home")
        val LAST_HOME = longPreferencesKey("last_home_run")
        val LAST_BT = longPreferencesKey("last_bt_run")
        val CHILD_HOST = stringPreferencesKey("child_host")
        val CHILD_PORT = intPreferencesKey("child_port")
        val CHILD_TOKEN = stringPreferencesKey("child_token")
        val CHILD_NAME = stringPreferencesKey("child_name")
        val CHILD_USER = stringPreferencesKey("child_user")
    }

    private val listSerializer = ListSerializer(Setup.serializer())

    val setups: Flow<List<Setup>> = store.data.map { prefs -> decode(prefs[Keys.SETUPS]) }

    val computer: Flow<Computer> = store.data.map { prefs ->
        Computer(
            host = prefs[Keys.HOST].orEmpty(),
            port = prefs[Keys.PORT] ?: 8765,
            token = prefs[Keys.TOKEN].orEmpty(),
            name = prefs[Keys.NAME].orEmpty(),
            mac = prefs[Keys.MAC].orEmpty(),
            wolEnabled = prefs[Keys.WOL] ?: false,
        )
    }

    private fun decode(json: String?): List<Setup> =
        if (json.isNullOrBlank()) emptyList()
        else runCatching { AppJson.decodeFromString(listSerializer, json) }.getOrDefault(emptyList())

    suspend fun currentSetups(): List<Setup> = setups.first()

    suspend fun currentComputer(): Computer = computer.first()

    suspend fun setup(id: String): Setup? = currentSetups().firstOrNull { it.id == id }

    suspend fun saveSetups(list: List<Setup>) {
        store.edit { it[Keys.SETUPS] = AppJson.encodeToString(listSerializer, list) }
        runCatching { SetupsWidget.refresh(appContext, list) }
    }

    /** Setup pod kafelkiem w szybkich ustawieniach (domyślnie pierwszy na liście). */
    suspend fun quickSetup(): Setup? {
        val id = store.data.first()[Keys.QUICK]
        val list = currentSetups()
        return list.firstOrNull { it.id == id } ?: list.firstOrNull()
    }

    val quickSetupId: Flow<String?> = store.data.map { it[Keys.QUICK] }

    /** Laptop z trybem dziecka (osobny od komputera z agentem NFC Start). */
    val child: Flow<io.github.leox1111111.nfcstart.child.ChildComputer> = store.data.map {
        io.github.leox1111111.nfcstart.child.ChildComputer(
            it[Keys.CHILD_HOST].orEmpty(), it[Keys.CHILD_PORT] ?: 8766, it[Keys.CHILD_TOKEN].orEmpty(),
            it[Keys.CHILD_NAME].orEmpty(), it[Keys.CHILD_USER].orEmpty(),
        )
    }

    suspend fun saveChild(c: io.github.leox1111111.nfcstart.child.ChildComputer?) = store.edit {
        if (c == null) {
            listOf(Keys.CHILD_HOST, Keys.CHILD_TOKEN, Keys.CHILD_NAME, Keys.CHILD_USER).forEach { k -> it.remove(k) }
        } else {
            it[Keys.CHILD_HOST] = c.host
            it[Keys.CHILD_PORT] = c.port
            it[Keys.CHILD_TOKEN] = c.token
            it[Keys.CHILD_NAME] = c.name
            it[Keys.CHILD_USER] = c.user
        }
    }

    val theme: Flow<String?> = store.data.map { it[Keys.THEME] }
    suspend fun setTheme(id: String) = store.edit { it[Keys.THEME] = id }

    /** Przekazywanie powiadomień telefonu na komputer. */
    val notifySettings: Flow<Pair<Boolean, Set<String>>> =
        store.data.map { (it[Keys.NOTIFY_ON] ?: false) to (it[Keys.NOTIFY_PKGS] ?: emptySet()) }
    suspend fun setNotify(on: Boolean, packages: Set<String>) = store.edit {
        it[Keys.NOTIFY_ON] = on
        it[Keys.NOTIFY_PKGS] = packages
    }

    /** Automatyczne uruchamianie: setup po słuchawkach Bluetooth / po powrocie do domu. */
    val triggers: Flow<Pair<String?, String?>> = store.data.map { it[Keys.TRIGGER_BT] to it[Keys.TRIGGER_HOME] }
    suspend fun setTriggers(bt: String?, home: String?) = store.edit {
        if (bt == null) it.remove(Keys.TRIGGER_BT) else it[Keys.TRIGGER_BT] = bt
        if (home == null) it.remove(Keys.TRIGGER_HOME) else it[Keys.TRIGGER_HOME] = home
    }

    /** Zwraca true i zapisuje czas, jeśli od ostatniego uruchomienia minęło co najmniej [minMs]. */
    suspend fun tryCooldown(home: Boolean, minMs: Long): Boolean {
        val key = if (home) Keys.LAST_HOME else Keys.LAST_BT
        val now = System.currentTimeMillis()
        var allowed = false
        store.edit {
            if (now - (it[key] ?: 0L) >= minMs) {
                it[key] = now
                allowed = true
            }
        }
        return allowed
    }

    suspend fun setQuickSetup(id: String) {
        store.edit { it[Keys.QUICK] = id }
    }

    suspend fun upsert(setup: Setup) {
        val now = System.currentTimeMillis() / 1000.0
        val updated = setup.copy(updatedAt = now)
        val list = currentSetups().toMutableList()
        val idx = list.indexOfFirst { it.id == setup.id }
        if (idx >= 0) list[idx] = updated else list.add(updated)
        saveSetups(list)
    }

    suspend fun delete(id: String) {
        saveSetups(currentSetups().filterNot { it.id == id })
    }

    suspend fun saveComputer(c: Computer) {
        store.edit {
            it[Keys.HOST] = c.host
            it[Keys.PORT] = c.port
            it[Keys.TOKEN] = c.token
            it[Keys.NAME] = c.name
            it[Keys.MAC] = c.mac
            it[Keys.WOL] = c.wolEnabled
        }
    }

    companion object {
        @Volatile
        private var instance: Repository? = null

        fun get(context: Context): Repository =
            instance ?: synchronized(this) {
                instance ?: Repository(context).also { instance = it }
            }
    }
}
