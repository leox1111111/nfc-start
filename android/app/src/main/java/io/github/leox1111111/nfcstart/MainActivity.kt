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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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
    }
}

/** Styl cyberpunk: zawsze ciemny, neonowy cyjan/magenta/żółty, czcionka monospace. */
object Neon {
    val Background = Color(0xFF0A0A12)
    val Surface = Color(0xFF12121F)
    val SurfaceHigh = Color(0xFF1A1A2E)
    val Cyan = Color(0xFF00F0FF)
    val Magenta = Color(0xFFFF2BD6)
    val Yellow = Color(0xFFFCEE0A)
    val Green = Color(0xFF39FF14)
    val Red = Color(0xFFFF3864)
    val Text = Color(0xFFE0F7FF)
    val Muted = Color(0xFF7A8BB0)
}

private val CyberColors = darkColorScheme(
    primary = Neon.Cyan,
    onPrimary = Neon.Background,
    primaryContainer = Color(0xFF003B40),
    onPrimaryContainer = Neon.Cyan,
    secondary = Neon.Magenta,
    onSecondary = Neon.Background,
    secondaryContainer = Color(0xFF3A0A33),
    onSecondaryContainer = Neon.Magenta,
    tertiary = Neon.Yellow,
    onTertiary = Neon.Background,
    background = Neon.Background,
    onBackground = Neon.Text,
    surface = Neon.Background,
    onSurface = Neon.Text,
    surfaceVariant = Neon.SurfaceHigh,
    onSurfaceVariant = Neon.Muted,
    surfaceContainer = Neon.Surface,
    surfaceContainerLow = Neon.Surface,
    surfaceContainerHigh = Neon.SurfaceHigh,
    surfaceContainerHighest = Neon.SurfaceHigh,
    outline = Neon.Magenta,
    outlineVariant = Color(0xFF2A3350),
    error = Neon.Red,
    onError = Neon.Background,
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
    MaterialTheme(
        colorScheme = CyberColors,
        typography = cyberTypography(),
        shapes = CyberShapes,
        content = content,
    )
}
