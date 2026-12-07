package io.github.leox1111111.nfcstart

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.shape.CutCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.leox1111111.nfcstart.auto.TriggerWorker
import io.github.leox1111111.nfcstart.files.DownloadWorker
import io.github.leox1111111.nfcstart.ui.NfcStartApp

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        setContent {
            AppTheme {
                NfcStartApp(vm)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        vm.checkConnection()
        vm.checkUpdate()
        // Pliki wysłane z komputera ("Wyślij na telefon")
        DownloadWorker.checkNow(this)
        DownloadWorker.schedule(this)
        // Nasłuch "powrotu do domu" (rejestracja wygasa po restarcie telefonu – odnawiamy)
        TriggerWorker.registerHomeNetwork(this, vm.triggers.value.second != null)
    }
}

/** Styl cyberpunk: zawsze ciemny, neonowy cyjan/magenta/żółty, czcionka monospace. */
/** Paleta kolorów motywu. Nazwy pól zostają "neonowe" we wszystkich motywach. */
data class Palette(
    val id: String,
    val label: String,
    val background: Color,
    val surface: Color,
    val surfaceHigh: Color,
    val cyan: Color,      // kolor główny
    val magenta: Color,   // akcent
    val yellow: Color,    // wyróżnienie
    val green: Color,
    val red: Color,
    val text: Color,
    val muted: Color,
)

object Themes {
    val CYBERPUNK = Palette(
        "cyberpunk", "Cyberpunk", Color(0xFF0A0A12), Color(0xFF12121F), Color(0xFF1A1A2E),
        Color(0xFF00F0FF), Color(0xFFFF2BD6), Color(0xFFFCEE0A), Color(0xFF39FF14), Color(0xFFFF3864),
        Color(0xFFE0F7FF), Color(0xFF7A8BB0),
    )
    val MATRIX = Palette(
        "matrix", "Matrix", Color(0xFF000500), Color(0xFF041204), Color(0xFF0A1F0A),
        Color(0xFF00FF41), Color(0xFF00B32C), Color(0xFFB6FF00), Color(0xFF39FF14), Color(0xFFFF3B3B),
        Color(0xFFCCFFD8), Color(0xFF4F8A5B),
    )
    val SYNTHWAVE = Palette(
        "synthwave", "Synthwave", Color(0xFF1A0B2E), Color(0xFF241040), Color(0xFF2E1552),
        Color(0xFFFF71CE), Color(0xFF01CDFE), Color(0xFFFFFB96), Color(0xFF05FFA1), Color(0xFFFF3864),
        Color(0xFFFCE8FF), Color(0xFF9C7FC2),
    )
    val ALL = listOf(CYBERPUNK, MATRIX, SYNTHWAVE)

    fun byId(id: String?): Palette = ALL.firstOrNull { it.id == id } ?: CYBERPUNK
}

/** Kolory bieżącego motywu. Zmiana [palette] przerysowuje cały interfejs. */
object Neon {
    var palette by mutableStateOf(Themes.CYBERPUNK)
    val Background get() = palette.background
    val Surface get() = palette.surface
    val SurfaceHigh get() = palette.surfaceHigh
    val Cyan get() = palette.cyan
    val Magenta get() = palette.magenta
    val Yellow get() = palette.yellow
    val Green get() = palette.green
    val Red get() = palette.red
    val Text get() = palette.text
    val Muted get() = palette.muted
}

private fun colorsFor(p: Palette) = darkColorScheme(
    primary = p.cyan,
    onPrimary = p.background,
    primaryContainer = p.cyan.copy(alpha = 0.25f),
    onPrimaryContainer = p.cyan,
    secondary = p.magenta,
    onSecondary = p.background,
    secondaryContainer = p.magenta.copy(alpha = 0.25f),
    onSecondaryContainer = p.magenta,
    tertiary = p.yellow,
    onTertiary = p.background,
    background = p.background,
    onBackground = p.text,
    surface = p.background,
    onSurface = p.text,
    surfaceVariant = p.surfaceHigh,
    onSurfaceVariant = p.muted,
    surfaceContainer = p.surface,
    surfaceContainerLow = p.surface,
    surfaceContainerHigh = p.surfaceHigh,
    surfaceContainerHighest = p.surfaceHigh,
    outline = p.magenta,
    outlineVariant = p.muted.copy(alpha = 0.4f),
    error = p.red,
    onError = p.background,
)

private fun cyberTypography(): Typography {
    val base = Typography()
    fun TextStyle.mono() = copy(fontFamily = FontFamily.Monospace)
    return Typography(
        displayLarge = base.displayLarge.mono(),
        displayMedium = base.displayMedium.mono(),
        displaySmall = base.displaySmall.mono(),
        headlineLarge = base.headlineLarge.mono().copy(fontWeight = FontWeight.Bold),
        headlineMedium = base.headlineMedium.mono().copy(fontWeight = FontWeight.Bold, color = Neon.Cyan),
        headlineSmall = base.headlineSmall.mono(),
        titleLarge = base.titleLarge.mono().copy(fontWeight = FontWeight.Bold),
        titleMedium = base.titleMedium.mono(),
        titleSmall = base.titleSmall.mono(),
        bodyLarge = base.bodyLarge.mono(),
        bodyMedium = base.bodyMedium.mono(),
        bodySmall = base.bodySmall.mono(),
        labelLarge = base.labelLarge.mono().copy(fontWeight = FontWeight.Bold, letterSpacing = 1.sp),
        labelMedium = base.labelMedium.mono(),
        labelSmall = base.labelSmall.mono(),
    )
}

private val CyberShapes = Shapes(
    extraSmall = CutCornerShape(2.dp),
    small = CutCornerShape(4.dp),
    medium = CutCornerShape(topStart = 0.dp, topEnd = 12.dp, bottomEnd = 0.dp, bottomStart = 12.dp),
    large = CutCornerShape(topStart = 0.dp, topEnd = 16.dp, bottomEnd = 0.dp, bottomStart = 16.dp),
    extraLarge = CutCornerShape(16.dp),
)

@Composable
fun AppTheme(content: @Composable () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val themeId by io.github.leox1111111.nfcstart.data.Repository.get(context).theme
        .collectAsState(initial = Neon.palette.id)
    androidx.compose.runtime.SideEffect { Neon.palette = Themes.byId(themeId) }
    MaterialTheme(
        colorScheme = colorsFor(Neon.palette),
        typography = cyberTypography(),
        shapes = CyberShapes,
        content = content,
    )
}
