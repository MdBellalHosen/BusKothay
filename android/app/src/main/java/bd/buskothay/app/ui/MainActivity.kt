package bd.buskothay.app.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import bd.buskothay.app.R
import bd.buskothay.app.service.ArrivalAlertService
import bd.buskothay.app.service.RideSharingService

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            BusKothayTheme {
                AppRoot(viewModel)
            }
        }
    }
}

@Composable
fun AppRoot(vm: MainViewModel) {
    val state by vm.state.collectAsStateWithLifecycle()
    val sharing by RideSharingService.status.collectAsStateWithLifecycle()
    val alert by ArrivalAlertService.active.collectAsStateWithLifecycle()
    val context = LocalContext.current

    var afterPermission by remember { mutableStateOf<(() -> Unit)?>(null) }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { granted ->
        if (granted[Manifest.permission.ACCESS_FINE_LOCATION] == true) {
            afterPermission?.invoke()
        } else {
            Toast.makeText(context, R.string.permission_denied, Toast.LENGTH_LONG).show()
        }
        afterPermission = null
    }

    val withLocationPermission: (() -> Unit) -> Unit = { action ->
        val wanted = buildList {
            add(Manifest.permission.ACCESS_FINE_LOCATION)
            add(Manifest.permission.ACCESS_COARSE_LOCATION)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) add(Manifest.permission.POST_NOTIFICATIONS)
        }
        val missing = wanted.filter {
            ContextCompat.checkSelfPermission(context, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isEmpty()) {
            action()
        } else {
            afterPermission = action
            permissionLauncher.launch(missing.toTypedArray())
        }
    }
    val startSharing = { withLocationPermission { RideSharingService.start(context) } }

    // The arrival alert needs only the notification permission, never location.
    val notifyLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    val onAlert: (bd.buskothay.app.service.AlertRequest?) -> Unit = { request ->
        if (request == null) {
            ArrivalAlertService.cancel(context)
        } else {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) !=
                PackageManager.PERMISSION_GRANTED
            ) {
                notifyLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
            ArrivalAlertService.start(context, request)
        }
    }

    if (state.showRecorder) {
        RecorderScreen(state = state, vm = vm, ensureLocationPermission = withLocationPermission)
    } else if (state.showOnboarding) {
        OnboardingScreen(
            onShare = {
                vm.finishOnboarding()
                startSharing()
            },
            onSkip = vm::finishOnboarding,
        )
    } else {
        MainScreen(
            state = state,
            sharing = sharing,
            vm = vm,
            onToggleSharing = { on -> if (on) startSharing() else RideSharingService.stop(context) },
            alert = alert,
            onAlert = onAlert,
        )
    }
}
