package bd.buskothay.app.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val Green = Color(0xFF0E7C4A)
private val GreenLight = Color(0xFF6FD3A0)
private val Amber = Color(0xFFF9A825)

private val LightColors = lightColorScheme(
    primary = Green,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFCDEEDC),
    onPrimaryContainer = Color(0xFF00210F),
    secondary = Amber,
    onSecondary = Color.Black,
)

private val DarkColors = darkColorScheme(
    primary = GreenLight,
    onPrimary = Color(0xFF00391C),
    primaryContainer = Color(0xFF005230),
    onPrimaryContainer = Color(0xFFCDEEDC),
    secondary = Amber,
    onSecondary = Color.Black,
)

@Composable
fun BusKothayTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (isSystemInDarkTheme()) DarkColors else LightColors,
        content = content,
    )
}
