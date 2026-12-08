package bd.buskothay.app

import android.app.Application
import bd.buskothay.app.service.ArrivalAlertService
import bd.buskothay.app.service.RideSharingService
import org.maplibre.android.MapLibre

class BusKothayApp : Application() {
    override fun onCreate() {
        super.onCreate()
        MapLibre.getInstance(this)
        RideSharingService.createChannel(this)
        ArrivalAlertService.createChannels(this)
    }
}
