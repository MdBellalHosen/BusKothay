package bd.buskothay.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import bd.buskothay.app.data.ApiClient
import bd.buskothay.app.service.RideSharingService
import bd.buskothay.app.data.AppSettings
import bd.buskothay.app.data.Arrival
import bd.buskothay.app.data.ResponseCache
import bd.buskothay.app.data.RouteDetail
import bd.buskothay.app.data.RouteSnapshot
import bd.buskothay.app.data.RouteSummary
import bd.buskothay.app.data.StopInfo
import bd.buskothay.app.record.TripLogWriter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class UiState(
    val loading: Boolean = true,
    /** Routes and stops are the phone's saved copy: no internet right now. */
    val offline: Boolean = false,
    val error: String? = null,
    val routes: List<RouteSummary> = emptyList(),
    val route: RouteDetail? = null,
    val direction: Int = 0,
    val snapshot: RouteSnapshot? = null,
    val stop: StopInfo? = null,
    val arrivals: List<Arrival> = emptyList(),
    val arrivalsUpdatedAtMs: Long = 0,
    val serverUrl: String = "",
    val showOnboarding: Boolean = false,
    val showRecorder: Boolean = false,
    val recordedFiles: List<java.io.File> = emptyList(),
    val uploading: String? = null,
    val recorderMessage: String? = null,
)

class MainViewModel(app: Application) : AndroidViewModel(app) {

    val settings = AppSettings(app)
    private val api = ApiClient(
        { settings.serverUrl },
        cache = ResponseCache(java.io.File(app.filesDir, "offline")),
    )

    private val _state = MutableStateFlow(
        UiState(serverUrl = settings.serverUrl, showOnboarding = !settings.onboardingDone),
    )
    val state: StateFlow<UiState> = _state.asStateFlow()

    private var liveJob: Job? = null
    private var arrivalsJob: Job? = null

    init {
        RideSharingService.loadBusHint(settings)
        loadRoutes()
    }

    /** "I'm on this bus" (or null: not on any picked bus). */
    fun setBusHint(routeId: String?) = RideSharingService.setBusHint(settings, routeId)

    fun loadRoutes() {
        _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            runCatching { api.routes() }
                .onSuccess { routes ->
                    _state.update { it.copy(routes = routes, loading = false, offline = api.offline) }
                    val pick = routes.firstOrNull { it.id == settings.selectedRouteId } ?: routes.firstOrNull()
                    if (pick != null) selectRoute(pick.id)
                }
                .onFailure { e -> _state.update { it.copy(loading = false, error = e.message ?: e.toString()) } }
        }
    }

    fun selectRoute(routeId: String) {
        settings.selectedRouteId = routeId
        liveJob?.cancel()
        arrivalsJob?.cancel()
        _state.update { it.copy(snapshot = null, arrivals = emptyList(), stop = null) }
        viewModelScope.launch {
            runCatching { api.route(routeId) }
                .onSuccess { detail ->
                    val savedStop = detail.stops.values.flatten().firstOrNull { it.id == settings.selectedStopId }
                    _state.update { it.copy(route = detail, error = null, offline = api.offline) }
                    if (savedStop != null) selectStop(savedStop)
                }
                .onFailure { e -> _state.update { it.copy(error = e.message ?: e.toString()) } }
        }
        liveJob = viewModelScope.launch {
            api.liveRoute(routeId).collect { snap -> _state.update { it.copy(snapshot = snap) } }
        }
    }

    fun selectDirection(direction: Int) {
        _state.update { it.copy(direction = direction) }
    }

    fun selectStop(stop: StopInfo) {
        settings.selectedStopId = stop.id
        _state.update { it.copy(stop = stop, arrivals = emptyList()) }
        arrivalsJob?.cancel()
        arrivalsJob = viewModelScope.launch {
            while (isActive) {
                runCatching { api.stopArrivals(stop.id) }
                    .onSuccess { list ->
                        _state.update { it.copy(arrivals = list, arrivalsUpdatedAtMs = System.currentTimeMillis()) }
                    }
                delay(10_000)
            }
        }
    }

    fun setServerUrl(url: String) {
        settings.serverUrl = url
        _state.update { it.copy(serverUrl = settings.serverUrl) }
        loadRoutes()
    }

    fun openRecorder(open: Boolean) {
        _state.update { it.copy(showRecorder = open, recorderMessage = null) }
        if (open) refreshRecordedFiles()
    }

    fun refreshRecordedFiles() {
        val dir = TripLogWriter.folder(getApplication<Application>().filesDir)
        val files = dir.listFiles { f -> f.name.endsWith(".jsonl") }?.sortedByDescending { it.name }.orEmpty()
        _state.update { it.copy(recordedFiles = files) }
    }

    fun upload(file: java.io.File) {
        _state.update { it.copy(uploading = file.name, recorderMessage = null) }
        viewModelScope.launch {
            val result = runCatching {
                val text = withContext(Dispatchers.IO) { file.readText() }
                api.uploadLabelledTrip(text)
            }
            _state.update {
                it.copy(
                    uploading = null,
                    recorderMessage = result.fold(
                        onSuccess = { id -> "✓ ${file.name} → $id" },
                        onFailure = { e -> "✗ ${file.name}: ${e.message}" },
                    ),
                )
            }
        }
    }

    fun delete(file: java.io.File) {
        file.delete()
        refreshRecordedFiles()
    }

    fun finishOnboarding() {
        settings.onboardingDone = true
        _state.update { it.copy(showOnboarding = false) }
    }
}
