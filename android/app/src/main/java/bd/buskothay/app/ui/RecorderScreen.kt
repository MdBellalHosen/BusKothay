package bd.buskothay.app.ui

import android.content.Context
import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import bd.buskothay.app.R
import bd.buskothay.app.record.TRIP_LABELS
import bd.buskothay.app.record.TripRecorderService
import java.io.File

private val LABEL_NAMES = mapOf(
    "bus" to R.string.label_bus,
    "rickshaw" to R.string.label_rickshaw,
    "cng" to R.string.label_cng,
    "car" to R.string.label_car,
    "motorbike" to R.string.label_motorbike,
    "walk" to R.string.label_walk,
    "other" to R.string.label_other,
)

/**
 * Trip recorder for the pilot: record how you travelled, tap at every bus stop,
 * then upload the file so the team can measure the app on real trips.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RecorderScreen(
    state: UiState,
    vm: MainViewModel,
    ensureLocationPermission: (onGranted: () -> Unit) -> Unit,
) {
    val context = LocalContext.current
    val recorder by TripRecorderService.status.collectAsStateWithLifecycle()
    val savedVersion by TripRecorderService.savedVersion.collectAsStateWithLifecycle()
    var label by rememberSaveable { mutableStateOf("bus") }
    var routeId by rememberSaveable { mutableStateOf<String?>(null) }
    var busName by rememberSaveable { mutableStateOf("") }

    LaunchedEffect(savedVersion) { vm.refreshRecordedFiles() }
    BackHandler { vm.openRecorder(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.recorder_title)) },
                navigationIcon = {
                    IconButton(onClick = { vm.openRecorder(false) }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
                    }
                },
            )
        },
    ) { padding ->
        LazyColumn(
            Modifier
                .padding(padding)
                .fillMaxSize(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Text(stringResource(R.string.recorder_intro), style = MaterialTheme.typography.bodyMedium)
            }
            if (!recorder.recording) {
                item {
                    Text(stringResource(R.string.recorder_how), style = MaterialTheme.typography.titleSmall)
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(TRIP_LABELS) { l ->
                            FilterChip(
                                selected = l == label,
                                onClick = { label = l },
                                label = { Text(stringResource(LABEL_NAMES.getValue(l))) },
                            )
                        }
                    }
                }
                if (label == "bus") {
                    item {
                        Text(stringResource(R.string.recorder_which_route), style = MaterialTheme.typography.titleSmall)
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            item {
                                FilterChip(
                                    selected = routeId == null,
                                    onClick = { routeId = null },
                                    label = { Text(stringResource(R.string.recorder_route_unknown)) },
                                )
                            }
                            items(state.routes, key = { it.id }) { r ->
                                FilterChip(
                                    selected = r.id == routeId,
                                    onClick = { routeId = r.id },
                                    label = { Text(routeTitle(r)) },
                                )
                            }
                        }
                    }
                    item {
                        OutlinedTextField(
                            value = busName,
                            onValueChange = { busName = it.take(60) },
                            label = { Text(stringResource(R.string.recorder_bus_name)) },
                            supportingText = { Text(stringResource(R.string.recorder_bus_name_hint)) },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                item {
                    Button(
                        onClick = {
                            ensureLocationPermission {
                                TripRecorderService.start(
                                    context,
                                    label,
                                    if (label == "bus") routeId else null,
                                    if (label == "bus") busName else "",
                                )
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text(stringResource(R.string.recorder_start)) }
                }
            } else {
                item { RecordingCard(recorder.label ?: "", recorder.fixes, recorder.stops, recorder.startedMs, context) }
            }

            item {
                Spacer(Modifier.height(8.dp))
                Text(stringResource(R.string.recorder_saved), style = MaterialTheme.typography.titleSmall)
                state.recorderMessage?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                if (state.recordedFiles.isEmpty()) {
                    Text(
                        stringResource(R.string.recorder_none),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(state.recordedFiles, key = { it.name }) { file ->
                val inProgress = recorder.recording && recorder.fileName == file.name
                SavedTripRow(
                    file = file,
                    enabled = !inProgress && state.uploading == null,
                    uploading = state.uploading == file.name,
                    onUpload = { vm.upload(file) },
                    onShare = { share(context, file) },
                    onDelete = { vm.delete(file) },
                )
            }
        }
    }
}

@Composable
private fun RecordingCard(label: String, fixes: Int, stops: Int, startedMs: Long, context: Context) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val minutes = ((System.currentTimeMillis() - startedMs) / 60_000).toInt()
            Text(
                stringResource(R.string.recorder_recording, stringResource(LABEL_NAMES[label] ?: R.string.label_other)),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
            )
            Text(stringResource(R.string.recorder_counts, minutes, fixes, stops), style = MaterialTheme.typography.bodyMedium)
            if (label == "bus") {
                Button(
                    onClick = { TripRecorderService.markStop(context) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(64.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.secondary),
                ) { Text(stringResource(R.string.recorder_bus_at_stop), style = MaterialTheme.typography.titleMedium) }
                Text(stringResource(R.string.recorder_tap_help), style = MaterialTheme.typography.bodySmall)
            }
            OutlinedButton(onClick = { TripRecorderService.finish(context) }, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.recorder_finish))
            }
        }
    }
}

@Composable
private fun SavedTripRow(
    file: File,
    enabled: Boolean,
    uploading: Boolean,
    onUpload: () -> Unit,
    onShare: () -> Unit,
    onDelete: () -> Unit,
) {
    Column {
        Text(file.name, style = MaterialTheme.typography.bodyMedium)
        Text(
            "${file.length() / 1024} KB",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row {
            TextButton(onClick = onUpload, enabled = enabled) {
                Text(stringResource(if (uploading) R.string.recorder_uploading else R.string.recorder_upload))
            }
            TextButton(onClick = onShare, enabled = enabled) { Text(stringResource(R.string.recorder_share)) }
            TextButton(onClick = onDelete, enabled = enabled) { Text(stringResource(R.string.recorder_delete)) }
        }
    }
}

private fun share(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
    val intent = Intent(Intent.ACTION_SEND)
        .setType("application/x-ndjson")
        .putExtra(Intent.EXTRA_STREAM, uri)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    context.startActivity(Intent.createChooser(intent, file.name))
}
