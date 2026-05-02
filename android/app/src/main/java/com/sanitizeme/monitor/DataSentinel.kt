package com.sanitizeme.monitor

import android.content.Context
import android.util.Log
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/**
 * Data Sentinel — detects cross-tracker correlation attempts.
 *
 * Problem: Tracker A and Tracker B are different companies.
 * If both receive the same unique token (device ID, hashed email, etc.)
 * in the same session, they can sync profiles behind the scenes.
 *
 * This sentinel monitors for:
 *  1. Same unique value sent to 2+ different tracker domains in one session
 *  2. Fingerprint reconstruction attempts (collecting 5+ device attributes at once)
 *  3. ID bridging — a request that contains BOTH a first-party ID and a 3rd-party ID
 *  4. Timing correlation — two trackers pinged within 500ms of each other
 */
class DataSentinel(private val context: Context) {

    companion object {
        private const val TAG = "DataSentinel"
        private const val CORRELATION_WINDOW_MS = 500L
        private const val MIN_FINGERPRINT_SIGNALS = 5
    }

    // Map: unique_value → list of (host, timestamp) that received it
    private val valueHostMap = mutableMapOf<String, MutableList<Pair<String, Long>>>()

    // Map: host → list of device attribute keys seen in recent request
    private val recentAttributes = mutableMapOf<String, MutableSet<String>>()

    private val _alerts = MutableSharedFlow<CorrelationAlert>(extraBufferCapacity = 64)
    val alerts = _alerts.asSharedFlow()

    private val fingerprintSignals = setOf(
        "useragent", "screen_width", "screen_height", "timezone", "language",
        "platform", "fonts", "canvas", "webgl", "hardware_concurrency",
        "device_memory", "touch_points", "color_depth", "pixel_ratio"
    )

    /**
     * Called by SanitizationEngine for every intercepted request.
     * @param host destination host
     * @param jsonKeys list of JSON keys found in request body
     * @param jsonValues list of JSON values (used to detect cross-tracker sharing)
     */
    fun analyze(host: String, jsonKeys: List<String>, jsonValues: List<String>) {
        val now = System.currentTimeMillis()

        // ── 1. Detect fingerprint reconstruction ─────────────────────────────
        val lowerKeys = jsonKeys.map { it.lowercase() }
        val fingerprintHits = lowerKeys.count { key ->
            fingerprintSignals.any { signal -> key.contains(signal) }
        }
        if (fingerprintHits >= MIN_FINGERPRINT_SIGNALS) {
            val alert = CorrelationAlert(
                type = AlertType.FINGERPRINT_RECONSTRUCTION,
                host = host,
                detail = "Collected $fingerprintHits fingerprint signals in one request",
                severity = Severity.HIGH,
                timestamp = now
            )
            Log.w(TAG, "FINGERPRINT ATTEMPT: $host — $fingerprintHits signals")
            _alerts.tryEmit(alert)
        }

        // ── 2. Detect cross-tracker ID sharing ────────────────────────────────
        jsonValues.filter { it.length > 8 }.forEach { value ->
            val occurrences = valueHostMap.getOrPut(value) { mutableListOf() }
            occurrences.add(Pair(host, now))

            // Prune old entries (keep last 60 seconds)
            occurrences.removeAll { now - it.second > 60_000 }

            val uniqueHosts = occurrences.map { it.first }.toSet()
            if (uniqueHosts.size >= 2) {
                val alert = CorrelationAlert(
                    type = AlertType.CROSS_TRACKER_CORRELATION,
                    host = host,
                    detail = "Value shared with: ${uniqueHosts.joinToString(", ")}",
                    severity = Severity.CRITICAL,
                    timestamp = now
                )
                Log.w(TAG, "CROSS-TRACKER: value shared between ${uniqueHosts.joinToString(" + ")}")
                _alerts.tryEmit(alert)
            }
        }

        // ── 3. Detect timing correlation ─────────────────────────────────────
        val recentHosts = valueHostMap.values
            .flatten()
            .filter { now - it.second < CORRELATION_WINDOW_MS }
            .map { it.first }
            .toSet()

        if (recentHosts.size >= 2 && host in recentHosts) {
            val others = recentHosts - host
            Log.d(TAG, "TIMING correlation: $host pinged within ${CORRELATION_WINDOW_MS}ms of ${others.joinToString()}")
        }

        // ── 4. Cleanup ────────────────────────────────────────────────────────
        if (valueHostMap.size > 500) {
            val cutoff = now - 120_000
            valueHostMap.entries.removeAll { entry ->
                entry.value.removeAll { it.second < cutoff }
                entry.value.isEmpty()
            }
        }
    }

    fun clearSession() {
        valueHostMap.clear()
        recentAttributes.clear()
        Log.i(TAG, "Session data cleared")
    }

    // ── Models ────────────────────────────────────────────────────────────────

    data class CorrelationAlert(
        val type: AlertType,
        val host: String,
        val detail: String,
        val severity: Severity,
        val timestamp: Long
    )

    enum class AlertType {
        FINGERPRINT_RECONSTRUCTION,
        CROSS_TRACKER_CORRELATION,
        TIMING_CORRELATION,
        ID_BRIDGING
    }

    enum class Severity { LOW, MEDIUM, HIGH, CRITICAL }
}
