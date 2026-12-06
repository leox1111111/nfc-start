package io.github.leox1111111.nfcstart.files

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import io.github.leox1111111.nfcstart.AppTheme
import io.github.leox1111111.nfcstart.MainActivity
import io.github.leox1111111.nfcstart.Neon
import io.github.leox1111111.nfcstart.data.Repository
import kotlinx.coroutines.launch

/** Cel "Udostępnij": kopiuje pliki i zleca wysyłkę na komputer, potem od razu się zamyka. */
class ShareActivity : ComponentActivity() {

    private var copied by mutableIntStateOf(0)
    private var total by mutableIntStateOf(0)
    private var notPaired by mutableStateOf(false)
    private var error by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val uris = sharedUris(intent)
        total = uris.size
        setContent { AppTheme { Content() } }
        if (uris.isEmpty()) {
            Toast.makeText(this, "Brak plików do wysłania", Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        lifecycleScope.launch {
            if (!Repository.get(this@ShareActivity).currentComputer().isPaired) {
                notPaired = true
                return@launch
            }
            try {
                val n = FileSender.stageAndSend(this@ShareActivity, uris) { done, _ -> copied = done }
                Toast.makeText(
                    applicationContext,
                    if (n == 1) "Wysyłam plik na komputer…" else "Wysyłam $n pliki na komputer…",
                    Toast.LENGTH_SHORT,
                ).show()
                finish()
            } catch (e: Exception) {
                error = "Nie udało się odczytać pliku: ${e.message ?: e.javaClass.simpleName}"
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun sharedUris(intent: Intent?): List<Uri> {
        intent ?: return emptyList()
        val list = when (intent.action) {
            Intent.ACTION_SEND -> listOfNotNull(
                if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_STREAM),
            )
            Intent.ACTION_SEND_MULTIPLE ->
                if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
            else -> null
        }
        return list.orEmpty().filterNotNull()
    }

    @androidx.compose.runtime.Composable
    private fun Content() {
        Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
            Card(
                border = BorderStroke(1.dp, Neon.Cyan),
                colors = CardDefaults.cardColors(containerColor = Neon.Background),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("// WYŚLIJ NA KOMPUTER", color = Neon.Magenta, style = MaterialTheme.typography.labelMedium)
                    when {
                        notPaired -> {
                            Text("Najpierw sparuj komputer w aplikacji (zakładka Komputer).")
                            Button(onClick = {
                                startActivity(Intent(this@ShareActivity, MainActivity::class.java))
                                finish()
                            }) { Text("OTWÓRZ NFC START") }
                        }
                        error != null -> {
                            Text(error!!, color = MaterialTheme.colorScheme.error)
                            TextButton(onClick = { finish() }) { Text("ZAMKNIJ") }
                        }
                        else -> {
                            Text("Przygotowuję $copied z $total…")
                            LinearProgressIndicator(
                                progress = { if (total > 0) copied / total.toFloat() else 0f },
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                }
            }
        }
    }
}
