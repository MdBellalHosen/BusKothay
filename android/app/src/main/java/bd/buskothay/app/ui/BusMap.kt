package bd.buskothay.app.ui

import android.graphics.Color
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import bd.buskothay.app.BuildConfig
import bd.buskothay.app.data.BusInfo
import bd.buskothay.app.data.RouteDetail
import bd.buskothay.app.data.StopInfo
import org.maplibre.android.camera.CameraPosition
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.Property
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.sources.GeoJsonSource
import org.maplibre.geojson.Feature
import org.maplibre.geojson.FeatureCollection
import org.maplibre.geojson.LineString
import org.maplibre.geojson.Point

/** MapLibre map with free OpenStreetMap tiles: the route line, its stops and live buses. */
@Composable
fun BusMap(
    route: RouteDetail?,
    buses: List<BusInfo>,
    selectedStop: StopInfo?,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val mapView = remember { MapView(context).apply { onCreate(null) } }
    var map by remember { mutableStateOf<MapLibreMap?>(null) }
    var style by remember { mutableStateOf<Style?>(null) }

    DisposableEffect(lifecycle, mapView) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> mapView.onStart()
                Lifecycle.Event.ON_RESUME -> mapView.onResume()
                Lifecycle.Event.ON_PAUSE -> mapView.onPause()
                Lifecycle.Event.ON_STOP -> mapView.onStop()
                Lifecycle.Event.ON_DESTROY -> mapView.onDestroy()
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }

    LaunchedEffect(mapView) {
        mapView.getMapAsync { m ->
            m.uiSettings.isRotateGesturesEnabled = false
            m.uiSettings.isTiltGesturesEnabled = false
            m.cameraPosition = CameraPosition.Builder().target(LatLng(23.78, 90.40)).zoom(11.5).build()
            m.setStyle(Style.Builder().fromUri(BuildConfig.MAP_STYLE_URL)) { s ->
                MapLayers.install(s)
                map = m
                style = s
            }
        }
    }

    AndroidView(factory = { mapView }, modifier = modifier)

    LaunchedEffect(style, route) {
        val s = style ?: return@LaunchedEffect
        val r = route ?: return@LaunchedEffect
        MapLayers.showRoute(s, r)
        val points = r.line.map { LatLng(it.lat, it.lon) }
        if (points.size >= 2) {
            val bounds = LatLngBounds.Builder().includes(points).build()
            map?.easeCamera(CameraUpdateFactory.newLatLngBounds(bounds, 80), 600)
        }
    }

    LaunchedEffect(style, buses, route) {
        val s = style ?: return@LaunchedEffect
        MapLayers.showBuses(s, buses, route?.summary?.color ?: "#1E88E5")
    }

    LaunchedEffect(style, selectedStop) {
        val s = style ?: return@LaunchedEffect
        MapLayers.showSelectedStop(s, selectedStop)
    }
}

private object MapLayers {
    private const val ROUTE = "bk-route"
    private const val STOPS = "bk-stops"
    private const val SELECTED = "bk-selected-stop"
    private const val BUSES = "bk-buses"
    private const val UNCONFIRMED = "#9E9E9E"

    fun install(style: Style) {
        listOf(ROUTE, STOPS, SELECTED, BUSES).forEach { style.addSource(GeoJsonSource(it)) }
        style.addLayer(
            LineLayer("$ROUTE-casing", ROUTE).withProperties(
                PropertyFactory.lineColor(Color.WHITE),
                PropertyFactory.lineWidth(9f),
                PropertyFactory.lineCap(Property.LINE_CAP_ROUND),
                PropertyFactory.lineJoin(Property.LINE_JOIN_ROUND),
            ),
        )
        style.addLayer(
            LineLayer("$ROUTE-line", ROUTE).withProperties(
                PropertyFactory.lineColor(Expression.toColor(Expression.get("color"))),
                PropertyFactory.lineWidth(5f),
                PropertyFactory.lineCap(Property.LINE_CAP_ROUND),
                PropertyFactory.lineJoin(Property.LINE_JOIN_ROUND),
            ),
        )
        style.addLayer(
            CircleLayer("$STOPS-layer", STOPS).withProperties(
                PropertyFactory.circleRadius(4.5f),
                PropertyFactory.circleColor(Color.WHITE),
                PropertyFactory.circleStrokeColor(Color.DKGRAY),
                PropertyFactory.circleStrokeWidth(1.5f),
            ),
        )
        style.addLayer(
            CircleLayer("$SELECTED-layer", SELECTED).withProperties(
                PropertyFactory.circleRadius(8f),
                PropertyFactory.circleColor(Color.parseColor("#F9A825")),
                PropertyFactory.circleStrokeColor(Color.WHITE),
                PropertyFactory.circleStrokeWidth(2f),
            ),
        )
        style.addLayer(
            CircleLayer("$BUSES-layer", BUSES).withProperties(
                PropertyFactory.circleRadius(9f),
                PropertyFactory.circleColor(Expression.toColor(Expression.get("color"))),
                PropertyFactory.circleOpacity(Expression.toNumber(Expression.get("opacity"))),
                PropertyFactory.circleStrokeColor(Color.WHITE),
                PropertyFactory.circleStrokeWidth(2.5f),
            ),
        )
    }

    fun showRoute(style: Style, route: RouteDetail) {
        val line = LineString.fromLngLats(route.line.map { Point.fromLngLat(it.lon, it.lat) })
        val feature = Feature.fromGeometry(line).apply { addStringProperty("color", route.summary.color) }
        style.getSourceAs<GeoJsonSource>(ROUTE)?.setGeoJson(feature)
        val stops = route.stops[0].orEmpty().map { Feature.fromGeometry(Point.fromLngLat(it.lon, it.lat)) }
        style.getSourceAs<GeoJsonSource>(STOPS)?.setGeoJson(FeatureCollection.fromFeatures(stops))
    }

    fun showBuses(style: Style, buses: List<BusInfo>, routeColor: String) {
        val features = buses.map { b ->
            Feature.fromGeometry(Point.fromLngLat(b.lon, b.lat)).apply {
                addStringProperty("color", if (b.confirmed) routeColor else UNCONFIRMED)
                addNumberProperty("opacity", if (b.ageS > 30) 0.45 else 1.0)
            }
        }
        style.getSourceAs<GeoJsonSource>(BUSES)?.setGeoJson(FeatureCollection.fromFeatures(features))
    }

    fun showSelectedStop(style: Style, stop: StopInfo?) {
        val features = listOfNotNull(stop?.let { Feature.fromGeometry(Point.fromLngLat(it.lon, it.lat)) })
        style.getSourceAs<GeoJsonSource>(SELECTED)?.setGeoJson(FeatureCollection.fromFeatures(features))
    }
}
