package bd.buskothay.app.data

/** "Tell me when the bus is N minutes away": which arrival, if any, is due now. */
object ArrivalAlert {
    const val DEFAULT_MINUTES = 5

    /**
     * The soonest arrival at the stop within [thresholdS] seconds, on [routeId]
     * (any route when null). Guessed buses that have not been heard from for
     * a while are skipped so a stale bus does not ring the alarm.
     */
    fun due(arrivals: List<Arrival>, routeId: String?, thresholdS: Int, maxAgeS: Double = 90.0): Arrival? =
        arrivals
            .filter { routeId == null || it.routeId == routeId }
            .filter { it.ageS <= maxAgeS }
            .filter { it.etaS <= thresholdS }
            .minByOrNull { it.etaS }
}
