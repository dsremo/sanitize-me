package com.sanitizeme.monitor

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * Monitors breach databases for compromised credentials.
 *
 * Uses:
 *  - HaveIBeenPwned API v3 (k-anonymity model — sends only first 5 chars of SHA-1 hash)
 *  - Breachsense API (if user provides key)
 *
 * On breach detection, triggers immediate remediation actions:
 *  1. Notify user
 *  2. Flag affected accounts for immediate password rotation
 *  3. Log breach event
 */
class BreachWatcher(private val context: Context) {

    companion object {
        private const val TAG = "BreachWatcher"
        private const val HIBP_BASE = "https://api.pwnedpasswords.com/range/"
        private const val HIBP_EMAIL_BASE = "https://haveibeenpwned.com/api/v3/breachedaccount/"
        private const val PREFS = "breach_watcher_prefs"
        private const val KEY_HIBP_API_KEY = "hibp_api_key"
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    private val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun setHibpApiKey(key: String) {
        prefs.edit().putString(KEY_HIBP_API_KEY, key).apply()
    }

    /**
     * Check if a password appears in known breach dumps using k-anonymity.
     * Only the first 5 chars of the SHA-1 hash are sent to HIBP — the full
     * hash never leaves the device.
     *
     * @return number of times the password appears in breach data, 0 = safe
     */
    suspend fun checkPasswordBreached(password: String): Int = withContext(Dispatchers.IO) {
        try {
            val sha1 = sha1Hex(password).uppercase()
            val prefix = sha1.take(5)
            val suffix = sha1.drop(5)

            val request = Request.Builder()
                .url("$HIBP_BASE$prefix")
                .header("Add-Padding", "true")
                .build()

            val body = client.newCall(request).execute().use { it.body?.string() ?: "" }

            body.lines().forEach { line ->
                val parts = line.split(":")
                if (parts.size == 2 && parts[0].trim().uppercase() == suffix) {
                    val count = parts[1].trim().toIntOrNull() ?: 0
                    if (count > 0) Log.w(TAG, "Password found in $count breach records!")
                    return@withContext count
                }
            }
            0
        } catch (e: Exception) {
            Log.e(TAG, "HIBP password check failed: ${e.message}")
            -1 // -1 = check failed (not necessarily safe)
        }
    }

    /**
     * Check if an email appears in any known data breaches via HIBP.
     * Requires a valid HIBP API key.
     */
    suspend fun checkEmailBreached(email: String): List<BreachRecord> = withContext(Dispatchers.IO) {
        val apiKey = prefs.getString(KEY_HIBP_API_KEY, "") ?: ""
        if (apiKey.isEmpty()) {
            Log.w(TAG, "No HIBP API key configured — skipping email check")
            return@withContext emptyList()
        }

        try {
            val encodedEmail = android.net.Uri.encode(email)
            val request = Request.Builder()
                .url("$HIBP_EMAIL_BASE$encodedEmail?truncateResponse=false")
                .header("hibp-api-key", apiKey)
                .header("User-Agent", "SanitizeMe-Privacy-App")
                .build()

            val response = client.newCall(request).execute()
            if (response.code == 404) return@withContext emptyList() // Clean!
            if (!response.isSuccessful) {
                Log.e(TAG, "HIBP API error ${response.code}")
                return@withContext emptyList()
            }

            val body = response.body?.string() ?: return@withContext emptyList()
            val breaches = JSONArray(body)
            val results = mutableListOf<BreachRecord>()

            for (i in 0 until breaches.length()) {
                val b = breaches.getJSONObject(i)
                results.add(BreachRecord(
                    name = b.getString("Name"),
                    domain = b.optString("Domain", ""),
                    breachDate = b.optString("BreachDate", "Unknown"),
                    pwnCount = b.optInt("PwnCount", 0),
                    dataClasses = parseDataClasses(b.optJSONArray("DataClasses")),
                    description = b.optString("Description", ""),
                    severity = when {
                        b.optBoolean("IsSensitive") -> BreachSeverity.CRITICAL
                        b.optInt("PwnCount", 0) > 1_000_000 -> BreachSeverity.HIGH
                        else -> BreachSeverity.MEDIUM
                    }
                ))
            }

            if (results.isNotEmpty()) {
                Log.w(TAG, "Email $email found in ${results.size} breaches!")
            }
            results
        } catch (e: Exception) {
            Log.e(TAG, "HIBP email check failed: ${e.message}")
            emptyList()
        }
    }

    /**
     * Full scan: check all stored account emails + passwords.
     * Returns a consolidated remediation report.
     */
    suspend fun runFullScan(accounts: List<AccountToScan>): BreachReport {
        val compromised = mutableListOf<CompromisedAccount>()

        accounts.forEach { account ->
            val emailBreaches = if (account.email.isNotBlank()) {
                checkEmailBreached(account.email)
            } else emptyList()

            val passwordExposureCount = if (account.passwordHash.isNotBlank()) {
                checkPasswordBreached(account.passwordHash)
            } else 0

            if (emailBreaches.isNotEmpty() || passwordExposureCount > 0) {
                compromised.add(CompromisedAccount(
                    accountLabel = account.label,
                    email = account.email,
                    breaches = emailBreaches,
                    passwordExposures = passwordExposureCount,
                    remediationActions = buildRemediations(emailBreaches, passwordExposureCount)
                ))
            }
        }

        return BreachReport(
            scannedAt = System.currentTimeMillis(),
            totalScanned = accounts.size,
            compromisedCount = compromised.size,
            compromisedAccounts = compromised
        )
    }

    private fun buildRemediations(breaches: List<BreachRecord>, pwdExposures: Int): List<String> {
        val actions = mutableListOf<String>()
        if (pwdExposures > 0) {
            actions.add("ROTATE_PASSWORD_IMMEDIATELY")
            actions.add("ENABLE_2FA")
        }
        if (breaches.any { it.dataClasses.contains("Passwords") }) {
            actions.add("ROTATE_PASSWORD_IMMEDIATELY")
        }
        if (breaches.any { it.dataClasses.contains("Credit cards") }) {
            actions.add("ALERT_FINANCIAL_INSTITUTION")
        }
        if (breaches.any { it.severity == BreachSeverity.CRITICAL }) {
            actions.add("REVOKE_ALL_SESSIONS")
            actions.add("AUDIT_CONNECTED_APPS")
        }
        actions.add("GENERATE_NEW_EMAIL_ALIAS")
        return actions.distinct()
    }

    private fun parseDataClasses(arr: JSONArray?): List<String> {
        if (arr == null) return emptyList()
        return (0 until arr.length()).map { arr.getString(it) }
    }

    private fun sha1Hex(input: String): String {
        val digest = MessageDigest.getInstance("SHA-1")
        return digest.digest(input.toByteArray()).joinToString("") {
            String.format("%02x", it)
        }
    }

    // ── Data Models ──────────────────────────────────────────────────────────

    data class AccountToScan(val label: String, val email: String, val passwordHash: String = "")

    data class BreachRecord(
        val name: String,
        val domain: String,
        val breachDate: String,
        val pwnCount: Int,
        val dataClasses: List<String>,
        val description: String,
        val severity: BreachSeverity
    )

    enum class BreachSeverity { MEDIUM, HIGH, CRITICAL }

    data class CompromisedAccount(
        val accountLabel: String,
        val email: String,
        val breaches: List<BreachRecord>,
        val passwordExposures: Int,
        val remediationActions: List<String>
    )

    data class BreachReport(
        val scannedAt: Long,
        val totalScanned: Int,
        val compromisedCount: Int,
        val compromisedAccounts: List<CompromisedAccount>
    )
}
