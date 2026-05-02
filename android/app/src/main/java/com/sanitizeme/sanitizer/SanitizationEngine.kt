package com.sanitizeme.sanitizer

import android.content.Context
import android.util.Log
import com.sanitizeme.identity.IdentityMapper
import com.sanitizeme.monitor.DataSentinel
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import java.security.SecureRandom

/**
 * Core sanitization engine.
 *
 * Two modes:
 *  - MASK   → replace PII values with "***" (safe, prevents data leakage)
 *  - POISON → replace PII with convincing fake data (poisons advertiser profiles)
 *
 * Also integrates:
 *  - IdentityMapper: rewrites real email → alias per destination host
 *  - DataSentinel: detects cross-tracker correlation attempts
 */
class SanitizationEngine(
    private val context: Context,
    private val blocklistManager: BlocklistManager,
    val identityMapper: IdentityMapper = IdentityMapper(context),
    val dataSentinel: DataSentinel = DataSentinel(context)
) {
    companion object {
        private const val TAG = "SanitizationEngine"
    }

    enum class Mode { MASK, POISON }

    var mode: Mode = Mode.MASK
    private val random = SecureRandom()
    private val fakeDataGenerator = FakeDataGenerator(random)

    // ── JSON Field Blocklist ────────────────────────────────────────────────
    private val sensitiveJsonKeys = setOf(
        // Identity
        "email", "e_mail", "emailAddress", "email_address",
        "phone", "phone_number", "phoneNumber", "mobile", "mobile_number",
        "name", "first_name", "last_name", "full_name", "firstName", "lastName",
        "username", "user_name",

        // Device identifiers
        "device_id", "deviceId", "device_uid",
        "advertising_id", "advertisingId", "adid", "ad_id",
        "idfa", "idfv", "gaid", "android_id", "androidId",
        "imei", "imsi", "serial_number",
        "mac_address", "macAddress", "wifi_mac", "bluetooth_mac",
        "fingerprint", "device_fingerprint",

        // Location
        "lat", "lng", "latitude", "longitude",
        "location", "geo", "gps", "coordinates",
        "city", "country", "zip", "zipcode", "postal_code",
        "ip", "ip_address", "ipAddress", "client_ip",

        // Session/tracking
        "user_id", "userId", "uid", "account_id",
        "session_id", "sessionId", "token", "auth_token",
        "cookie", "tracking_id", "trackingId",
        "client_id", "clientId", "install_id",

        // Behavioral
        "search_query", "query", "search_term",
        "url", "referrer", "page_url", "last_url",
        "purchase_history", "browsing_history",
        "age", "gender", "birthday", "date_of_birth"
    )

    // ── HTTP Header Blocklist ───────────────────────────────────────────────
    private val sensitiveHeaders = setOf(
        "Cookie", "Set-Cookie",
        "Authorization", "X-Auth-Token",
        "X-Device-ID", "X-Device-Id",
        "X-Advertising-ID", "X-IDFA", "X-GAID",
        "X-User-ID", "X-User-Id",
        "X-Session-ID", "X-Session-Id",
        "X-Client-ID", "X-Client-Id",
        "X-Request-ID",                      // keep generic ones but strip tracking ones
        "X-Forwarded-For",
        "CF-Connecting-IP",
        "True-Client-IP",
        "X-Real-IP",
        "X-FB-HTTP-Engine",                  // Facebook telemetry
        "X-FB-Client-IP",
        "X-IG-App-ID",                       // Instagram app ID
        "X-Goog-Encode-Response-If-Executable"
    )

    // ── JSON Sanitization ───────────────────────────────────────────────────

    // destinationHost is set by LocalProxy before calling sanitizeJsonBody
    var currentDestinationHost: String = ""
    var realEmail: String = ""  // Set from Settings — user's actual email to protect

    fun sanitizeJsonBody(rawBody: String): String {
        if (rawBody.isBlank()) return rawBody
        return try {
            // ── Step 1: Replace real email with alias (IdentityMapper) ────────
            val emailRewritten = if (realEmail.isNotBlank() && currentDestinationHost.isNotBlank()) {
                runBlocking {
                    identityMapper.rewriteEmailInBody(rawBody, currentDestinationHost, realEmail)
                }
            } else rawBody

            // ── Step 2: Standard JSON field masking / poisoning ───────────────
            val sanitized = when {
                emailRewritten.trimStart().startsWith('{') -> {
                    val obj = JSONObject(emailRewritten)
                    sanitizeJsonObject(obj).toString()
                }
                emailRewritten.trimStart().startsWith('[') -> {
                    val arr = JSONArray(emailRewritten)
                    sanitizeJsonArray(arr).toString()
                }
                else -> emailRewritten
            }

            // ── Step 3: Feed DataSentinel for correlation detection ────────────
            try {
                val keys = extractAllKeys(sanitized)
                val values = extractAllValues(sanitized)
                dataSentinel.analyze(currentDestinationHost, keys, values)
            } catch (_: Exception) {}

            sanitized
        } catch (e: Exception) {
            Log.d(TAG, "Body is not valid JSON, skipping sanitization")
            rawBody
        }
    }

    private fun extractAllKeys(json: String): List<String> {
        val keys = mutableListOf<String>()
        val regex = Regex("\"([^\"]+)\"\\s*:")
        regex.findAll(json).forEach { keys.add(it.groupValues[1]) }
        return keys
    }

    private fun extractAllValues(json: String): List<String> {
        val values = mutableListOf<String>()
        val regex = Regex(":\\s*\"([^\"]{8,})\"")  // Only string values ≥8 chars
        regex.findAll(json).forEach { values.add(it.groupValues[1]) }
        return values
    }

    private fun sanitizeJsonObject(obj: JSONObject): JSONObject {
        val result = JSONObject()
        obj.keys().forEach { key ->
            val value = obj.get(key)
            result.put(key, when {
                isSensitiveKey(key) -> replaceValue(key, value)
                value is JSONObject -> sanitizeJsonObject(value)
                value is JSONArray -> sanitizeJsonArray(value)
                else -> value
            })
        }
        return result
    }

    private fun sanitizeJsonArray(arr: JSONArray): JSONArray {
        val result = JSONArray()
        for (i in 0 until arr.length()) {
            val value = arr.get(i)
            result.put(when (value) {
                is JSONObject -> sanitizeJsonObject(value)
                is JSONArray -> sanitizeJsonArray(value)
                else -> value
            })
        }
        return result
    }

    private fun isSensitiveKey(key: String): Boolean {
        val lower = key.lowercase()
        return sensitiveJsonKeys.any { lower == it || lower.contains(it) }
    }

    private fun replaceValue(key: String, originalValue: Any): Any {
        return when (mode) {
            Mode.MASK -> when (originalValue) {
                is String -> "***"
                is Int, is Long, is Double -> 0
                is Boolean -> false
                else -> "***"
            }
            Mode.POISON -> fakeDataGenerator.generate(key, originalValue)
        }
    }

    // ── Header Sanitization ─────────────────────────────────────────────────

    fun sanitizeHeaders(headers: Map<String, String>): Map<String, String> {
        return headers.filter { (key, _) ->
            val shouldStrip = sensitiveHeaders.any { it.equals(key, ignoreCase = true) }
            if (shouldStrip) Log.d(TAG, "Stripped header: $key")
            !shouldStrip
        }
    }

    // ── URL Query Parameter Sanitization ────────────────────────────────────

    fun sanitizeUrl(url: String): String {
        return try {
            val uri = android.net.Uri.parse(url)
            val builder = uri.buildUpon()
            val queryParams = uri.queryParameterNames

            queryParams.forEach { param ->
                if (isSensitiveKey(param)) {
                    builder.setQueryParameter(param, if (mode == Mode.MASK) "***" else
                        fakeDataGenerator.generate(param, uri.getQueryParameter(param) ?: "").toString())
                }
            }
            builder.build().toString()
        } catch (e: Exception) {
            url
        }
    }
}
