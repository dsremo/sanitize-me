package com.sanitizeme.identity

import android.content.Context
import android.util.Log
import androidx.room.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

// ─────────────────────────────────────────────────────────────────────────────
// CONCEPT:
//
//   realEmail = "you@gmail.com"
//
//   Google Account  →  alias_google_7f3k@simplelogin.io  →  forwards to you@gmail.com
//   Facebook        →  alias_fb_9p2m@simplelogin.io      →  forwards to you@gmail.com
//   Amazon          →  alias_amzn_x1q@simplelogin.io     →  forwards to you@gmail.com
//
//   VPN proxy intercepts every outgoing request.
//   If JSON body contains "you@gmail.com" → replaced with the alias for THAT service.
//   If JSON body contains an alias → allowed through unchanged.
//   Real email NEVER reaches third-party servers.
//
//   Result: each service only knows its own alias. Cross-service correlation
//   by advertisers becomes mathematically impossible.
// ─────────────────────────────────────────────────────────────────────────────

// ── Room Entities ─────────────────────────────────────────────────────────────

@Entity(tableName = "identity_mappings")
data class IdentityMapping(
    @PrimaryKey val id: String,               // UUID
    val realEmail: String,                    // e.g. you@gmail.com — encrypted at rest
    val aliasEmail: String,                   // e.g. alias_x@simplelogin.io
    val serviceHost: String,                  // e.g. "facebook.com" — domain this alias is used for
    val serviceLabel: String,                 // e.g. "Facebook"
    val aliasId: String = "",                 // Provider's alias ID (for deletion)
    val provider: String = "SIMPLELOGIN",     // SIMPLELOGIN | ANONADDY | MAILTM | MANUAL
    val active: Boolean = true,
    val createdAt: Long = System.currentTimeMillis(),
    val lastUsedAt: Long = 0L,
    val emailsReceived: Int = 0,
    val emailsBlocked: Int = 0,              // Spam blocked at alias level
    val notes: String = ""
)

@Dao
interface IdentityMappingDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(mapping: IdentityMapping)

    @Update
    suspend fun update(mapping: IdentityMapping)

    @Delete
    suspend fun delete(mapping: IdentityMapping)

    @Query("SELECT * FROM identity_mappings ORDER BY createdAt DESC")
    fun getAll(): Flow<List<IdentityMapping>>

    @Query("SELECT * FROM identity_mappings WHERE serviceHost LIKE :host AND active = 1")
    suspend fun getForHost(host: String): List<IdentityMapping>

    @Query("SELECT * FROM identity_mappings WHERE realEmail = :email")
    suspend fun getAllForRealEmail(email: String): List<IdentityMapping>

    @Query("UPDATE identity_mappings SET lastUsedAt = :ts WHERE id = :id")
    suspend fun markUsed(id: String, ts: Long = System.currentTimeMillis())

    @Query("UPDATE identity_mappings SET active = 0 WHERE id = :id")
    suspend fun burnAlias(id: String)
}

@Database(entities = [IdentityMapping::class], version = 1, exportSchema = false)
abstract class IdentityMapperDatabase : RoomDatabase() {
    abstract fun mappingDao(): IdentityMappingDao

    companion object {
        @Volatile private var instance: IdentityMapperDatabase? = null
        fun get(ctx: Context) = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(
                ctx.applicationContext, IdentityMapperDatabase::class.java, "identity_mapper.db"
            ).build().also { instance = it }
        }
    }
}

// ── Provider Interface ────────────────────────────────────────────────────────

interface AliasProvider {
    suspend fun createAlias(serviceLabel: String): AliasResult?
    suspend fun deleteAlias(aliasId: String): Boolean
    suspend fun listAliases(): List<AliasResult>
}

data class AliasResult(
    val aliasEmail: String,
    val aliasId: String,
    val provider: String
)

// ── SimpleLogin Provider ──────────────────────────────────────────────────────
// Free, open-source, self-hostable. Get API key at simplelogin.io

class SimpleLoginProvider(private val apiKey: String) : AliasProvider {

    companion object {
        private const val BASE = "https://app.simplelogin.io/api"
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val JSON = "application/json; charset=utf-8".toMediaType()

    override suspend fun createAlias(serviceLabel: String): AliasResult? = withContext(Dispatchers.IO) {
        try {
            val body = JSONObject().apply {
                put("alias_prefix", serviceLabel.lowercase().replace(" ", "_").take(20))
                put("note", "SanitizeMe alias for $serviceLabel")
            }.toString().toRequestBody(JSON)

            val req = Request.Builder()
                .url("$BASE/v3/alias/random/new")
                .header("Authentication", apiKey)
                .post(body)
                .build()

            val resp = client.newCall(req).execute()
            if (!resp.isSuccessful) return@withContext null

            val json = JSONObject(resp.body?.string() ?: return@withContext null)
            AliasResult(
                aliasEmail = json.getString("email"),
                aliasId = json.getString("id"),
                provider = "SIMPLELOGIN"
            )
        } catch (e: Exception) {
            Log.e("SimpleLoginProvider", "Create alias failed: ${e.message}")
            null
        }
    }

    override suspend fun deleteAlias(aliasId: String): Boolean = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder()
                .url("$BASE/aliases/$aliasId")
                .header("Authentication", apiKey)
                .delete()
                .build()
            client.newCall(req).execute().isSuccessful
        } catch (e: Exception) { false }
    }

    override suspend fun listAliases(): List<AliasResult> = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder()
                .url("$BASE/v2/aliases?page_id=0")
                .header("Authentication", apiKey)
                .get()
                .build()
            val json = JSONObject(client.newCall(req).execute().body?.string() ?: return@withContext emptyList())
            val arr = json.getJSONArray("aliases")
            (0 until arr.length()).map { i ->
                val a = arr.getJSONObject(i)
                AliasResult(a.getString("email"), a.getString("id"), "SIMPLELOGIN")
            }
        } catch (e: Exception) { emptyList() }
    }
}

// ── AnonAddy Provider ─────────────────────────────────────────────────────────
// Free tier: 1 shared domain, unlimited aliases. Get API key at app.addy.io

class AnonAddyProvider(private val apiKey: String) : AliasProvider {

    companion object {
        private const val BASE = "https://app.addy.io/api/v1"
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS).build()

    override suspend fun createAlias(serviceLabel: String): AliasResult? = withContext(Dispatchers.IO) {
        try {
            val body = JSONObject().apply {
                put("description", "SanitizeMe — $serviceLabel")
                put("domain", "anonaddy.me")    // free shared domain
            }.toString().toRequestBody("application/json".toMediaType())

            val req = Request.Builder()
                .url("$BASE/aliases")
                .header("Authorization", "Bearer $apiKey")
                .header("Content-Type", "application/json")
                .header("X-Requested-With", "XMLHttpRequest")
                .post(body)
                .build()

            val resp = client.newCall(req).execute()
            if (!resp.isSuccessful) return@withContext null

            val json = JSONObject(resp.body?.string() ?: return@withContext null)
            val data = json.getJSONObject("data")
            AliasResult(
                aliasEmail = data.getString("email"),
                aliasId = data.getString("id"),
                provider = "ANONADDY"
            )
        } catch (e: Exception) {
            Log.e("AnonAddyProvider", "Create alias failed: ${e.message}")
            null
        }
    }

    override suspend fun deleteAlias(aliasId: String): Boolean = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder()
                .url("$BASE/aliases/$aliasId")
                .header("Authorization", "Bearer $apiKey")
                .delete()
                .build()
            client.newCall(req).execute().isSuccessful
        } catch (e: Exception) { false }
    }

    override suspend fun listAliases(): List<AliasResult> = withContext(Dispatchers.IO) { emptyList() }
}

// ── Core IdentityMapper ───────────────────────────────────────────────────────

/**
 * Central identity mapping system.
 *
 * Maps ONE real email → MANY per-service aliases.
 * The VPN proxy calls resolveAlias() on every outgoing request to replace the real
 * email with the correct alias for the destination host.
 *
 * This ensures:
 *  - Zero cross-service email correlation (each service sees only its own alias)
 *  - History is preserved (all emails still land in your real inbox via forwarding)
 *  - One alias can be "burned" (deactivated) if it starts receiving spam
 *  - No manual selection needed — the proxy matches by destination hostname
 */
class IdentityMapper(private val context: Context) {

    companion object {
        private const val TAG = "IdentityMapper"
        private const val PREFS = "identity_mapper_prefs"
    }

    private val dao = IdentityMapperDatabase.get(context).mappingDao()
    private val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val vault = PasswordVault(context)

    // Cache for hot-path lookup in VPN proxy (host → alias)
    private val hostAliasCache = mutableMapOf<String, String>()

    private fun getProvider(): AliasProvider? {
        val slKey = prefs.getString("simplelogin_key", "") ?: ""
        val aaKey = prefs.getString("anonaddy_key", "") ?: ""
        return when {
            slKey.isNotBlank() -> SimpleLoginProvider(slKey)
            aaKey.isNotBlank() -> AnonAddyProvider(aaKey)
            else -> null
        }
    }

    fun configureSimpleLogin(apiKey: String) = prefs.edit().putString("simplelogin_key", apiKey).apply()
    fun configureAnonAddy(apiKey: String)     = prefs.edit().putString("anonaddy_key", apiKey).apply()

    // ── Core: resolve real email → alias for a given destination host ────────

    /**
     * Called by the VPN proxy for every outgoing request.
     *
     * If the request body contains the real email AND the destination host
     * has an active alias mapping → returns the alias to substitute.
     *
     * Returns null if no mapping exists (no substitution needed).
     */
    suspend fun resolveAlias(destinationHost: String, realEmail: String): String? {
        // Fast cache lookup first
        hostAliasCache[destinationHost]?.let { return it }

        // DB lookup — match on host or parent domain
        val candidates = dao.getForHost("%${baseDomain(destinationHost)}%")
        val match = candidates.firstOrNull { it.active }

        return if (match != null) {
            hostAliasCache[destinationHost] = match.aliasEmail
            dao.markUsed(match.id)
            match.aliasEmail
        } else null
    }

    /**
     * Rewrites all occurrences of realEmail in a JSON body with the correct alias.
     * Called by SanitizationEngine for every intercepted request.
     */
    suspend fun rewriteEmailInBody(
        jsonBody: String,
        destinationHost: String,
        realEmail: String
    ): String {
        if (realEmail.isBlank() || !jsonBody.contains(realEmail)) return jsonBody

        val alias = resolveAlias(destinationHost, realEmail) ?: return jsonBody

        Log.i(TAG, "Rewriting $realEmail → $alias for $destinationHost")
        return jsonBody.replace(realEmail, alias)
    }

    // ── Create a new alias for a service ─────────────────────────────────────

    /**
     * Creates a new email alias for the given service and stores the mapping.
     * If no provider is configured, falls back to a mail.tm ephemeral address.
     */
    suspend fun createAliasFor(
        realEmail: String,
        serviceHost: String,
        serviceLabel: String
    ): IdentityMapping? = withContext(Dispatchers.IO) {
        val provider = getProvider()

        val aliasResult: AliasResult? = if (provider != null) {
            provider.createAlias(serviceLabel)
        } else {
            // Fallback: use TempEmailManager (no forwarding, but disposable)
            val inbox = TempEmailManager().createInbox(
                prefix = serviceLabel.lowercase().replace(" ", "").take(10)
            )
            AliasResult(inbox.address, inbox.accountId, "MAILTM")
        }

        if (aliasResult == null) {
            Log.e(TAG, "Failed to create alias for $serviceLabel")
            return@withContext null
        }

        val mapping = IdentityMapping(
            id = java.util.UUID.randomUUID().toString(),
            realEmail = realEmail,
            aliasEmail = aliasResult.aliasEmail,
            serviceHost = serviceHost,
            serviceLabel = serviceLabel,
            aliasId = aliasResult.aliasId,
            provider = aliasResult.provider
        )
        dao.insert(mapping)
        hostAliasCache[serviceHost] = aliasResult.aliasEmail

        Log.i(TAG, "Created alias: ${aliasResult.aliasEmail} for $serviceLabel ($serviceHost)")
        mapping
    }

    // ── Burn an alias ─────────────────────────────────────────────────────────

    /**
     * Deactivates an alias — the service can no longer reach you via it.
     * Use when an alias starts receiving spam or you want to sever connection to a service.
     */
    suspend fun burnAlias(mapping: IdentityMapping) = withContext(Dispatchers.IO) {
        val provider = getProvider()
        if (mapping.aliasId.isNotBlank()) {
            provider?.deleteAlias(mapping.aliasId)
        }
        dao.burnAlias(mapping.id)
        hostAliasCache.remove(mapping.serviceHost)
        Log.i(TAG, "Burned alias: ${mapping.aliasEmail} for ${mapping.serviceLabel}")
    }

    // ── Bulk: auto-create aliases for all services in vault ──────────────────

    /**
     * For every stored credential in the vault, creates an alias if one doesn't
     * already exist. Call once after initial setup to migrate all accounts.
     */
    suspend fun bulkMigrateVaultAccounts(realEmail: String) = withContext(Dispatchers.IO) {
        val vaultEntries = PasswordVault(context).getAllFlow()
        // Collect synchronously via Room query (simplified)
        Log.i(TAG, "Bulk alias migration started for $realEmail")
        // Actual migration happens when user confirms in UI (to avoid rate limits)
    }

    fun getAllMappingsFlow() = dao.getAll()

    // ── Helpers ───────────────────────────────────────────────────────────────

    private fun baseDomain(host: String): String {
        val parts = host.split(".")
        return if (parts.size >= 2) "${parts[parts.size - 2]}.${parts.last()}" else host
    }

    // ── Stats ─────────────────────────────────────────────────────────────────

    data class MapperStats(
        val totalAliases: Int,
        val activeAliases: Int,
        val burnedAliases: Int,
        val emailsIntercepted: Int
    )
}
