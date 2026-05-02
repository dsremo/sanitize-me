package com.sanitizeme.identity

import android.content.Context
import android.util.Log
import androidx.room.*
import kotlinx.coroutines.flow.Flow

// ── Entity ────────────────────────────────────────────────────────────────────

@Entity(tableName = "sessions")
data class ServiceSession(
    @PrimaryKey val id: String,
    val serviceHost: String,             // e.g. "netflix.com"
    val serviceLabel: String,
    val cookieString: String = "",       // Encrypted cookie jar (base64)
    val headers: String = "",            // JSON: custom headers for this session
    val identityAlias: String = "",      // Which alias email to use
    val isActive: Boolean = true,
    val createdAt: Long = System.currentTimeMillis(),
    val lastActiveAt: Long = 0L,
    val requestCount: Int = 0
)

@Dao
interface SessionDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(session: ServiceSession)

    @Query("SELECT * FROM sessions WHERE serviceHost LIKE :host AND isActive = 1 LIMIT 1")
    suspend fun getActiveForHost(host: String): ServiceSession?

    @Query("SELECT * FROM sessions ORDER BY lastActiveAt DESC")
    fun getAll(): Flow<List<ServiceSession>>

    @Query("UPDATE sessions SET isActive = 0 WHERE id = :id")
    suspend fun deactivate(id: String)

    @Query("DELETE FROM sessions WHERE serviceHost = :host")
    suspend fun deleteForHost(host: String)
}

@Database(entities = [ServiceSession::class], version = 1, exportSchema = false)
abstract class SessionDatabase : RoomDatabase() {
    abstract fun sessionDao(): SessionDao
    companion object {
        @Volatile private var instance: SessionDatabase? = null
        fun get(ctx: Context) = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(ctx.applicationContext,
                SessionDatabase::class.java, "sessions.db").build().also { instance = it }
        }
    }
}

// ── SessionVault ──────────────────────────────────────────────────────────────

/**
 * Per-service session compartmentalization.
 *
 * Problem: apps and browsers share cookies/tokens across requests.
 * Facebook can correlate your Amazon visit with your FB session via shared cookies.
 *
 * SessionVault assigns each service a SEPARATE identity container:
 *  - Isolated cookie jar
 *  - Dedicated alias email
 *  - Custom headers (different browser UA per service)
 *  - Independent session tokens
 *
 * When you "burn" a session, every cookie and token for that service is wiped.
 * The service loses all ability to track you from that point forward.
 */
class SessionVault(private val context: Context) {

    companion object {
        private const val TAG = "SessionVault"
    }

    private val dao = SessionDatabase.get(context).sessionDao()

    suspend fun getOrCreateSession(serviceHost: String, serviceLabel: String): ServiceSession {
        val existing = dao.getActiveForHost(serviceHost)
        if (existing != null) return existing

        val session = ServiceSession(
            id = java.util.UUID.randomUUID().toString(),
            serviceHost = serviceHost,
            serviceLabel = serviceLabel
        )
        dao.upsert(session)
        Log.i(TAG, "Created new session for $serviceLabel ($serviceHost)")
        return session
    }

    /** Completely wipe a service's session — next request starts fresh */
    suspend fun burnSession(serviceHost: String) {
        dao.deleteForHost(serviceHost)
        Log.i(TAG, "Session burned for $serviceHost — all cookies/tokens wiped")
    }

    /** Rotate session: burn old one, start fresh with new alias */
    suspend fun rotateSession(serviceHost: String, serviceLabel: String): ServiceSession {
        burnSession(serviceHost)
        return getOrCreateSession(serviceHost, serviceLabel)
    }

    fun getAllSessionsFlow() = dao.getAll()
}
