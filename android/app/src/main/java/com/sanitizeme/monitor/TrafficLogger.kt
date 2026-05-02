package com.sanitizeme.monitor

import android.content.Context
import android.util.Log
import androidx.room.*
import kotlinx.coroutines.flow.Flow
import java.text.SimpleDateFormat
import java.util.*

// ── Room Entity ─────────────────────────────────────────────────────────────

@Entity(tableName = "traffic_events")
data class TrafficEvent(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val timestamp: Long = System.currentTimeMillis(),
    val type: String,           // "INTERCEPTED", "SANITIZED", "BLOCKED", "ALLOWED"
    val host: String,
    val port: Int,
    val srcPort: Int = 0,
    val originalSize: Int = 0,
    val sanitizedSize: Int = 0,
    val fieldsStripped: Int = 0,
    val url: String = "",
    val note: String = ""
)

@Dao
interface TrafficEventDao {
    @Insert
    suspend fun insert(event: TrafficEvent): Long

    @Query("SELECT * FROM traffic_events ORDER BY timestamp DESC LIMIT :limit")
    fun getRecent(limit: Int = 200): Flow<List<TrafficEvent>>

    @Query("SELECT * FROM traffic_events WHERE type = 'BLOCKED' ORDER BY timestamp DESC LIMIT :limit")
    fun getBlocked(limit: Int = 100): Flow<List<TrafficEvent>>

    @Query("SELECT COUNT(*) FROM traffic_events WHERE type = 'SANITIZED'")
    fun countSanitized(): Flow<Int>

    @Query("SELECT COUNT(*) FROM traffic_events WHERE type = 'BLOCKED'")
    fun countBlocked(): Flow<Int>

    @Query("SELECT host, COUNT(*) as count FROM traffic_events WHERE type = 'BLOCKED' GROUP BY host ORDER BY count DESC LIMIT 10")
    fun topBlockedHosts(): Flow<List<HostCount>>

    @Query("DELETE FROM traffic_events WHERE timestamp < :before")
    suspend fun pruneOlderThan(before: Long)

    @Query("SELECT COUNT(*), SUM(fieldsStripped) FROM traffic_events WHERE date(timestamp/1000, 'unixepoch') = date('now')")
    fun todayStats(): Flow<DayStats>
}

data class HostCount(val host: String, val count: Int)

data class DayStats(val count: Int, val totalFieldsStripped: Int)

@Database(entities = [TrafficEvent::class], version = 1, exportSchema = false)
abstract class TrafficDatabase : RoomDatabase() {
    abstract fun trafficEventDao(): TrafficEventDao

    companion object {
        @Volatile private var instance: TrafficDatabase? = null
        fun get(context: Context) = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(
                context.applicationContext,
                TrafficDatabase::class.java,
                "sanitizeme_traffic.db"
            ).build().also { instance = it }
        }
    }
}

// ── Logger ───────────────────────────────────────────────────────────────────

/**
 * Logs all VPN traffic events to local Room DB.
 * Data never leaves the device — this is purely for the in-app dashboard.
 */
class TrafficLogger(private val context: Context) {

    companion object {
        private const val TAG = "TrafficLogger"
        // Auto-prune events older than 7 days
        private const val RETENTION_MS = 7L * 24 * 60 * 60 * 1000
    }

    private val dao = TrafficDatabase.get(context).trafficEventDao()

    fun logIntercepted(host: String, destPort: Int, srcPort: Int) {
        Log.d(TAG, "INTERCEPTED $host:$destPort")
        insertAsync(TrafficEvent(
            type = "INTERCEPTED",
            host = host,
            port = destPort,
            srcPort = srcPort
        ))
    }

    fun logSanitized(url: String, original: String, sanitized: String) {
        val strippedFields = countDiff(original, sanitized)
        Log.i(TAG, "SANITIZED $url — $strippedFields fields cleaned")
        insertAsync(TrafficEvent(
            type = "SANITIZED",
            host = extractHost(url),
            port = 0,
            url = url,
            originalSize = original.length,
            sanitizedSize = sanitized.length,
            fieldsStripped = strippedFields,
            note = "Stripped $strippedFields PII fields"
        ))
    }

    fun logBlocked(host: String, reason: String = "") {
        Log.i(TAG, "BLOCKED $host — $reason")
        insertAsync(TrafficEvent(
            type = "BLOCKED",
            host = host,
            port = 0,
            note = reason
        ))
    }

    fun logAllowed(host: String) {
        insertAsync(TrafficEvent(type = "ALLOWED", host = host, port = 0))
    }

    fun getRecentFlow(limit: Int = 200) = dao.getRecent(limit)
    fun getBlockedFlow() = dao.getBlocked()
    fun countSanitizedFlow() = dao.countSanitized()
    fun countBlockedFlow() = dao.countBlocked()
    fun topBlockedHostsFlow() = dao.topBlockedHosts()
    fun todayStatsFlow() = dao.todayStats()

    /** Prune old entries — call from nightly WorkManager task */
    suspend fun prune() {
        val cutoff = System.currentTimeMillis() - RETENTION_MS
        dao.pruneOlderThan(cutoff)
        Log.i(TAG, "Pruned traffic logs older than 7 days")
    }

    private fun insertAsync(event: TrafficEvent) {
        // Fire-and-forget on IO thread; logging must not block packet processing
        kotlinx.coroutines.GlobalScope.launch(kotlinx.coroutines.Dispatchers.IO) {
            try { dao.insert(event) } catch (e: Exception) {
                Log.e(TAG, "Failed to insert traffic event: ${e.message}")
            }
        }
    }

    private fun countDiff(original: String, sanitized: String): Int {
        var count = 0
        var i = 0
        while (i < sanitized.length - 4) {
            if (sanitized[i] == '"' && sanitized.substring(i).startsWith("\"***\"")) count++
            i++
        }
        return count
    }

    private fun extractHost(url: String): String = try {
        java.net.URL(url).host
    } catch (_: Exception) { url.take(50) }

    private fun formatTime(ts: Long): String =
        SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date(ts))
}
