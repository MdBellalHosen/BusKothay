package bd.buskothay.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import bd.buskothay.app.R
import bd.buskothay.app.data.Arrival
import bd.buskothay.app.data.RouteSummary
import bd.buskothay.app.data.StopInfo
import bd.buskothay.app.ride.RideState
import bd.buskothay.app.service.AlertRequest
import bd.buskothay.app.service.RideSharingService
import bd.buskothay.app.service.SharingStatus

/** Bangla name when the phone is set to Bangla and one exists. */
@Composable
fun localized(name: String, nameBn: String): String {
    val lang = LocalConfiguration.current.locales[0].language
    return if (lang == "bn" && nameBn.isNotBlank()) nameBn else name
}

/** What riders call a route: its bus company if known, else "id · name". */
@Composable
fun routeTitle(r: RouteSummary): String {
    val op = r.operators.firstOrNull()
    return if (op != null) localized(op.name, op.nameBn) else "${r.id} · ${localized(r.name, r.nameBn)}"
}

fun parseColor(hex: String): Color =
    runCatching { Color(android.graphics.Color.parseColor(hex)) }.getOrDefault(Color(0xFF1E88E5))

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    state: UiState,
    sharing: SharingStatus,
    vm: MainViewModel,
    onToggleSharing: (Boolean) -> Unit,
    alert: AlertRequest? = null,
    onAlert: (AlertRequest?) -> Unit = {},
) {
    var showSettings by rememberSaveable { mutableStateOf(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.app_name), fontWeight = FontWeight.Bold) },
                actions = {
                    TextButton(onClick = { vm.openRecorder(true) }) { Text(stringResource(R.string.recorder_open)) }
                    IconButton(onClick = { showSettings = true }) {
                        Icon(Icons.Filled.Settings, contentDescription = stringResource(R.string.settings))
                    }
                },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .padding(padding)
                .fillMaxSize(),
        ) {
            var query by rememberSaveable { mutableStateOf("") }
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text(stringResource(R.string.search_bus)) },
                singleLine = true,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = 12.dp, end = 12.dp, top = 6.dp),
            )
            RouteChips(filterRoutes(state.routes, query), state.route?.summary?.id, vm::selectRoute)
            state.error?.let { ErrorBanner(it, onRetry = vm::loadRoutes) }
            if (state.offline && state.error == null) OfflineBanner(onRetry = vm::loadRoutes)
            Box(
                Modifier
                    .weight(1f)
                    .fillMaxWidth(),
            ) {
                BusMap(
                    route = state.route,
                    buses = state.snapshot?.buses.orEmpty(),
                    selectedStop = state.stop,
                    modifier = Modifier.fillMaxSize(),
                )
                state.snapshot?.let { snap ->
                    LiveBadge(
                        snap.buses.size,
                        Modifier
                            .align(Alignment.TopEnd)
                            .padding(8.dp),
                    )
                }
            }
            BottomPanel(state, sharing, vm, onToggleSharing, alert, onAlert)
        }
    }

    if (showSettings) {
        SettingsDialog(
            current = state.serverUrl,
            onSave = {
                vm.setServerUrl(it)
                showSettings = false
            },
            onDismiss = { showSettings = false },
        )
    }
}

@Composable
private fun RouteChips(routes: List<RouteSummary>, selectedId: String?, onSelect: (String) -> Unit) {
    LazyRow(
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        items(routes, key = { it.id }) { r ->
            FilterChip(
                selected = r.id == selectedId,
                onClick = { onSelect(r.id) },
                label = { Text(routeTitle(r)) },
                leadingIcon = {
                    Box(
                        Modifier
                            .size(10.dp)
                            .background(parseColor(r.color), CircleShape),
                    )
                },
            )
        }
    }
}

@Composable
private fun OfflineBanner(onRetry: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, modifier = Modifier.fillMaxWidth().padding(8.dp)) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(R.string.offline_note),
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onRetry) { Text(stringResource(R.string.retry)) }
        }
    }
}

/** "Tell me when the bus is 5 minutes away" for the chosen stop and route. */
@Composable
private fun AlertRow(state: UiState, alert: AlertRequest?, onAlert: (AlertRequest?) -> Unit) {
    val stop = state.stop ?: return
    val route = state.route?.summary ?: return
    val stopName = localized(stop.name, stop.nameBn)
    val routeName = routeTitle(route)
    Row(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (alert != null && alert.stopId == stop.id) {
            Text(
                stringResource(R.string.alert_set, alert.routeName, alert.stopName),
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = { onAlert(null) }) { Text(stringResource(R.string.alert_cancel)) }
        } else {
            OutlinedButton(onClick = {
                onAlert(AlertRequest(stop.id, stopName, route.id, routeName))
            }) {
                Text(stringResource(R.string.alert_button, bd.buskothay.app.data.ArrivalAlert.DEFAULT_MINUTES))
            }
        }
    }
}

@Composable
private fun ErrorBanner(message: String, onRetry: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.errorContainer, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(R.string.error_server, message),
                color = MaterialTheme.colorScheme.onErrorContainer,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onRetry) { Text(stringResource(R.string.retry)) }
        }
    }
}

@Composable
private fun LiveBadge(count: Int, modifier: Modifier = Modifier) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.primary,
        shadowElevation = 2.dp,
    ) {
        Text(
            stringResource(R.string.live_buses, count),
            color = MaterialTheme.colorScheme.onPrimary,
            style = MaterialTheme.typography.labelMedium,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
        )
    }
}

@Composable
private fun BottomPanel(
    state: UiState,
    sharing: SharingStatus,
    vm: MainViewModel,
    onToggleSharing: (Boolean) -> Unit,
    alert: AlertRequest?,
    onAlert: (AlertRequest?) -> Unit,
) {
    Surface(tonalElevation = 3.dp, modifier = Modifier.fillMaxWidth()) {
        Column(
            Modifier
                .navigationBarsPadding()
                .padding(vertical = 8.dp),
        ) {
            SharingRow(sharing, onToggleSharing)
            val route = state.route
            if (route != null) OnThisBusRow(route.summary, vm)
            HorizontalDivider(Modifier.padding(vertical = 6.dp))
            if (route != null) {
                LazyRow(
                    contentPadding = PaddingValues(horizontal = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(route.summary.directions, key = { it.direction }) { d ->
                        FilterChip(
                            selected = d.direction == state.direction,
                            onClick = { vm.selectDirection(d.direction) },
                            label = { Text(stringResource(R.string.direction_to, d.to ?: "")) },
                        )
                    }
                }
                StopChips(route.stops[state.direction].orEmpty(), state.stop?.id, vm::selectStop)
                Arrivals(state)
                AlertRow(state, alert, onAlert)
            }
        }
    }
}

/** Routes whose company, name, Bangla name or id contains the query (case ignored). */
fun filterRoutes(routes: List<RouteSummary>, query: String): List<RouteSummary> {
    val q = query.trim().lowercase()
    if (q.isEmpty()) return routes
    return routes.filter { r ->
        (listOf(r.id, r.name, r.nameBn) + r.aliases + r.operators.flatMap { listOf(it.name, it.nameBn) })
            .any { it.lowercase().contains(q) }
    }
}

/** "I'm on this bus": tells the server which company's bus this phone is on. */
@Composable
private fun OnThisBusRow(route: RouteSummary, vm: MainViewModel) {
    val hint by RideSharingService.busHint.collectAsState()
    Row(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (hint == route.id) {
            Text(
                stringResource(R.string.on_this_bus_yes, routeTitle(route)),
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = { vm.setBusHint(null) }) { Text(stringResource(R.string.on_this_bus_undo)) }
        } else {
            OutlinedButton(onClick = { vm.setBusHint(route.id) }, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.on_this_bus, routeTitle(route)))
            }
        }
    }
}

@Composable
private fun SharingRow(sharing: SharingStatus, onToggle: (Boolean) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(stringResource(R.string.share_title), style = MaterialTheme.typography.titleSmall)
            val status = when {
                !sharing.running -> stringResource(R.string.share_off)
                sharing.state == RideState.CANDIDATE -> stringResource(R.string.share_checking)
                sharing.state == RideState.RIDING && sharing.routeId != null ->
                    stringResource(R.string.share_riding_route, sharing.routeId)
                sharing.state == RideState.RIDING -> stringResource(R.string.share_riding)
                else -> stringResource(R.string.share_waiting)
            }
            Text(status, style = MaterialTheme.typography.bodySmall)
            if (sharing.running && sharing.sent > 0) {
                Text(
                    stringResource(R.string.share_pings, sharing.sent),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            sharing.problem?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
        }
        Switch(checked = sharing.running, onCheckedChange = onToggle)
    }
}

@Composable
private fun StopChips(stops: List<StopInfo>, selectedId: String?, onSelect: (StopInfo) -> Unit) {
    LazyRow(
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        items(stops, key = { it.id }) { s ->
            FilterChip(
                selected = s.id == selectedId,
                onClick = { onSelect(s) },
                label = { Text(localized(s.name, s.nameBn)) },
            )
        }
    }
}

@Composable
private fun Arrivals(state: UiState) {
    Column(Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
        val stop = state.stop
        if (stop == null) {
            Text(stringResource(R.string.pick_stop), style = MaterialTheme.typography.bodyMedium)
            return@Column
        }
        Text(
            stringResource(R.string.arriving_at, localized(stop.name, stop.nameBn)),
            style = MaterialTheme.typography.titleSmall,
        )
        Spacer(Modifier.size(4.dp))
        if (state.arrivals.isEmpty()) {
            Text(
                stringResource(R.string.no_buses),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            state.arrivals.take(4).forEach { a -> ArrivalRow(a, state) }
        }
    }
}

@Composable
private fun ArrivalRow(a: Arrival, state: UiState) {
    val route = state.routes.firstOrNull { it.id == a.routeId }
    val towards = route?.directions?.firstOrNull { it.direction == a.direction }?.to
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier
                .size(12.dp)
                .background(if (a.confirmed) parseColor(route?.color ?: "#1E88E5") else Color.Gray, CircleShape),
        )
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            val title = if (route != null) routeTitle(route) else a.routeId
            Text(
                if (towards != null) "$title · " + stringResource(R.string.direction_to, towards) else title,
                style = MaterialTheme.typography.bodyMedium,
            )
            val distance = stringResource(R.string.distance_km, a.distanceM / 1000.0)
            val uncertain = stringResource(R.string.route_uncertain)
            val detail = if (a.confirmed) distance else "$distance · $uncertain"
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text(
            if (a.etaS < 60) stringResource(R.string.eta_now) else stringResource(R.string.eta_min, a.etaS / 60),
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
        )
    }
}

@Composable
private fun SettingsDialog(current: String, onSave: (String) -> Unit, onDismiss: () -> Unit) {
    var url by rememberSaveable { mutableStateOf(current) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.settings)) },
        text = {
            Column {
                OutlinedTextField(
                    value = url,
                    onValueChange = { url = it },
                    label = { Text(stringResource(R.string.server_url)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.size(8.dp))
                Text(stringResource(R.string.server_help), style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = { TextButton(onClick = { onSave(url) }) { Text(stringResource(R.string.save)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
    )
}
