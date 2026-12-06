package io.github.leox1111111.nfcstart.shortcuts

import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.Toast
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.work.RunSetupWorker
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

/** Kafelek w szybkich ustawieniach: uruchamia setup wybrany w aplikacji ("Ustaw na kafelek"). */
class SetupTile : TileService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    override fun onStartListening() {
        scope.launch {
            val setup = Repository.get(this@SetupTile).quickSetup()
            qsTile?.apply {
                label = setup?.name ?: "NFC Start"
                if (android.os.Build.VERSION.SDK_INT >= 29) {
                    subtitle = if (setup == null) "wybierz setup w aplikacji" else "uruchom setup"
                }
                state = if (setup == null) Tile.STATE_INACTIVE else Tile.STATE_ACTIVE
                updateTile()
            }
        }
    }

    override fun onClick() {
        scope.launch {
            val setup = Repository.get(this@SetupTile).quickSetup()
            if (setup == null) {
                Toast.makeText(applicationContext, "Wybierz setup: edycja setupu → Ustaw na kafelek", Toast.LENGTH_LONG).show()
                return@launch
            }
            RunSetupWorker.enqueue(applicationContext, setup.id, "tile")
            Toast.makeText(applicationContext, "NFC Start: ${setup.name}", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
