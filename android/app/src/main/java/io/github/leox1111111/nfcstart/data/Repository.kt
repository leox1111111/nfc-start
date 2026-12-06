package io.github.leox1111111.nfcstart.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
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
