package com.sanitizeme.identity

import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Manages ephemeral email addresses via the mail.tm REST API.
 *
 * Workflow:
 *  1. createInbox()     → generates a random address (e.g. x7k9q@mail.tm)
 *  2. waitForEmail()    → polls until a verification email arrives
 *  3. destroyInbox()    → deletes the account permanently
 *
 * The address exists only for the duration of one registration flow.
 * No link between your real identity and the service you signed up for.
 *
 * API docs: https://api.mail.tm
 */
class TempEmailManager {

    companion object {
        private const val TAG = "TempEmailManager"
        private const val BASE_URL = "https://api.mail.tm"
        private const val POLL_INTERVAL_MS = 3000L
        private const val MAX_POLL_ATTEMPTS = 40   // 2 minutes total
    }

    private val JSON = "application/json; charset=utf-8".toMediaType()

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    // ── Domain Discovery ─────────────────────────────────────────────────────

    /** Fetch a valid mail.tm domain to use for address generation */
    suspend fun getAvailableDomain(): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$BASE_URL/domains").get().build()
        val body = client.newCall(req).execute().use { it.body?.string() ?: "[]" }
        val arr = org.json.JSONArray(body)
        if (arr.length() == 0) throw IllegalStateException("No available mail.tm domains")
        arr.getJSONObject(0).getString("domain")
    }

    // ── Inbox Creation ───────────────────────────────────────────────────────

    /**
     * Creates a new ephemeral inbox with a random address.
     * Returns the full TempInbox object including JWT token for subsequent API calls.
     */
    suspend fun createInbox(
        prefix: String? = null,
        password: String = generatePassword()
    ): TempInbox = withContext(Dispatchers.IO) {
        val domain = getAvailableDomain()
        val address = "${prefix ?: randomWord()}_${randomSuffix()}@$domain"

        Log.i(TAG, "Creating temp inbox: $address")

        // Register the account
        val registerBody = JSONObject().apply {
            put("address", address)
            put("password", password)
        }.toString().toRequestBody(JSON)

        val registerReq = Request.Builder()
            .url("$BASE_URL/accounts")
            .post(registerBody)
            .build()

        val regResponse = client.newCall(registerReq).execute()
        if (!regResponse.isSuccessful && regResponse.code != 422) { // 422 = already exists
            throw IllegalStateException("Failed to create inbox: HTTP ${regResponse.code}")
        }

        // Authenticate and get JWT token
        val authBody = JSONObject().apply {
            put("address", address)
            put("password", password)
        }.toString().toRequestBody(JSON)

        val authReq = Request.Builder()
            .url("$BASE_URL/token")
            .post(authBody)
            .build()

        val authResponse = client.newCall(authReq).execute()
        val authJson = JSONObject(authResponse.body?.string() ?: "{}")
        val token = authJson.optString("token", "")
        val accountId = authJson.optString("id", "")

        if (token.isEmpty()) throw IllegalStateException("Authentication failed for $address")

        Log.i(TAG, "Inbox ready: $address")
        TempInbox(
            address = address,
            password = password,
            token = token,
            accountId = accountId,
            createdAt = System.currentTimeMillis()
        )
    }

    // ── Message Polling ──────────────────────────────────────────────────────

    /**
     * Polls for incoming messages. Blocks until a message arrives or timeout.
     * Use for OTP / verification email flows.
     */
    suspend fun waitForEmail(
        inbox: TempInbox,
        timeoutMs: Long = 120_000L
    ): InboxMessage? = withContext(Dispatchers.IO) {
        val deadline = System.currentTimeMillis() + timeoutMs
        Log.i(TAG, "Waiting for email at ${inbox.address}...")

        while (System.currentTimeMillis() < deadline) {
            val messages = fetchMessages(inbox)
            if (messages.isNotEmpty()) {
                val msg = messages.first()
                Log.i(TAG, "Email received: ${msg.subject} from ${msg.from}")
                return@withContext msg
            }
            delay(POLL_INTERVAL_MS)
        }
        Log.w(TAG, "Timeout waiting for email at ${inbox.address}")
        null
    }

    suspend fun fetchMessages(inbox: TempInbox): List<InboxMessage> = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("$BASE_URL/messages")
            .header("Authorization", "Bearer ${inbox.token}")
            .get()
            .build()

        val body = client.newCall(req).execute().use { it.body?.string() ?: "{}" }
        val json = JSONObject(body)
        val members = json.optJSONArray("hydra:member") ?: return@withContext emptyList()

        (0 until members.length()).map { i ->
            val m = members.getJSONObject(i)
            InboxMessage(
                id = m.getString("id"),
                from = m.optJSONObject("from")?.optString("address") ?: "",
                subject = m.optString("subject", "(no subject)"),
                intro = m.optString("intro", ""),
                receivedAt = m.optString("createdAt", ""),
                seen = m.optBoolean("seen", false)
            )
        }
    }

    /** Fetch full message body (HTML/text) by message ID */
    suspend fun fetchMessageBody(inbox: TempInbox, messageId: String): String = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("$BASE_URL/messages/$messageId")
            .header("Authorization", "Bearer ${inbox.token}")
            .get()
            .build()

        val body = client.newCall(req).execute().use { it.body?.string() ?: "{}" }
        val json = JSONObject(body)
        json.optString("text", json.optString("html", ""))
    }

    // ── Inbox Destruction ────────────────────────────────────────────────────

    /**
     * Permanently deletes the inbox. Call after registration is complete.
     * The address becomes invalid — all future emails bounce.
     */
    suspend fun destroyInbox(inbox: TempInbox) = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder()
                .url("$BASE_URL/accounts/${inbox.accountId}")
                .header("Authorization", "Bearer ${inbox.token}")
                .delete()
                .build()
            val code = client.newCall(req).execute().code
            Log.i(TAG, "Inbox ${inbox.address} destroyed (HTTP $code)")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to destroy inbox ${inbox.address}: ${e.message}")
        }
    }

    // ── Helpers ──────────────────────────────────────────────────────────────

    private fun randomWord(): String {
        val words = listOf("blue", "quick", "cold", "fast", "dark", "bright", "sharp", "cool")
        return words.random()
    }

    private fun randomSuffix(): String = (1000..9999).random().toString()

    private fun generatePassword(): String {
        val chars = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#"
        return (1..16).map { chars.random() }.joinToString("")
    }

    // ── Data Models ──────────────────────────────────────────────────────────

    data class TempInbox(
        val address: String,
        val password: String,
        val token: String,
        val accountId: String,
        val createdAt: Long,
        val expiresAt: Long = createdAt + 30 * 60 * 1000L  // 30 min default TTL
    )

    data class InboxMessage(
        val id: String,
        val from: String,
        val subject: String,
        val intro: String,
        val receivedAt: String,
        val seen: Boolean
    )
}
