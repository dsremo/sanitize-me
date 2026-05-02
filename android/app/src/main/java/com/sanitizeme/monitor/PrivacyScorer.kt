package com.sanitizeme.monitor

import android.content.Context
import android.util.Log
import androidx.room.*
import kotlinx.coroutines.flow.Flow

// ── Room Entity ───────────────────────────────────────────────────────────────

@Entity(tableName = "app_privacy_scores")
data class AppPrivacyScore(
    @PrimaryKey val packageName: String,
    val appLabel: String,
    val score: Int,                     // 0 (terrible) → 100 (clean)
    val grade: String,                  // A+, A, B, C, D, F
    val totalRequests: Int,
    val sanitizedRequests: Int,
    val blockedRequests: Int,
    val trackerDomainsContacted: Int,
    val piiFieldsSent: Int,              // Total PII fields intercepted
    val topTrackers: String,             // JSON array of top 3 tracker hosts
    val lastUpdated: Long = System.currentTimeMillis()
)

@Dao
interface AppPrivacyScoreDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(score: AppPrivacyScore)

    @Query("SELECT * FROM app_privacy_scores ORDER BY score ASC")
    fun getAllOrderedByScore(): Flow<List<AppPrivacyScore>>

    @Query("SELECT * FROM app_privacy_scores WHERE packageName = :pkg")
    suspend fun getFor(pkg: String): AppPrivacyScore?
}

@Database(entities = [AppPrivacyScore::class], version = 1, exportSchema = false)
abstract class PrivacyScoreDatabase : RoomDatabase() {
    abstract fun dao(): AppPrivacyScoreDao
    companion object {
        @Volatile private var instance: PrivacyScoreDatabase? = null
        fun get(ctx: Context) = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(ctx.applicationContext,
                PrivacyScoreDatabase::class.java, "privacy_scores.db").build().also { instance = it }
        }
    }
}

// ── Scorer ────────────────────────────────────────────────────────────────────

/**
 * Computes a 0-100 privacy score for each installed app based on observed
 * network behaviour through the VPN proxy.
 *
 * Scoring model:
 *   Base score: 100
 *   −20  per unique tracker domain contacted
 *   −5   per PII field sent (capped at −30)
 *   −10  if app ignores sanitization (sends raw PII after masking)
 *   +10  if app uses certificate pinning (harder to MitM but more privacy-aware)
 *   −15  if app contacts known data broker APIs
 *
 * Grade:  90-100 = A+,  80-89 = A,  65-79 = B,  50-64 = C,  35-49 = D,  <35 = F
 */
class PrivacyScorer(private val context: Context) {

    companion object {
        private const val TAG = "PrivacyScorer"

        // Known data broker / ad network API domains that are especially egregious
        private val CRITICAL_DOMAINS = setOf(
            "graph.facebook.com", "api.segment.io", "api.amplitude.com",
            "api.mixpanel.com", "app.appsflyer.com", "api.adjust.com",
            "sdk.iad-01.branchmetrics.io", "firebaselogging-pa.googleapis.com",
            "app-measurement.com", "doubleclick.net"
        )
    }

    private val dao = PrivacyScoreDatabase.get(context).dao()

    /**
     * Called by TrafficLogger after every request is processed.
     * Updates the running score for the originating app.
     */
    suspend fun recordEvent(
        packageName: String,
        appLabel: String,
        host: String,
        piiFieldsStripped: Int,
        wasBlocked: Boolean,
        wasSanitized: Boolean
    ) {
        val existing = dao.getFor(packageName)
        val current = existing ?: AppPrivacyScore(
            packageName = packageName, appLabel = appLabel, score = 100, grade = "A+",
            totalRequests = 0, sanitizedRequests = 0, blockedRequests = 0,
            trackerDomainsContacted = 0, piiFieldsSent = 0, topTrackers = "[]"
        )

        val isCritical = CRITICAL_DOMAINS.any { host.contains(it) }
        val newScore = computeScore(
            trackers = current.trackerDomainsContacted + (if (wasBlocked) 1 else 0),
            piiFields = current.piiFieldsSent + piiFieldsStripped,
            criticalHits = if (isCritical) 1 else 0
        )

        dao.upsert(current.copy(
            score = newScore,
            grade = toGrade(newScore),
            totalRequests = current.totalRequests + 1,
            sanitizedRequests = current.sanitizedRequests + (if (wasSanitized) 1 else 0),
            blockedRequests = current.blockedRequests + (if (wasBlocked) 1 else 0),
            trackerDomainsContacted = current.trackerDomainsContacted + (if (wasBlocked) 1 else 0),
            piiFieldsSent = current.piiFieldsSent + piiFieldsStripped,
            lastUpdated = System.currentTimeMillis()
        ))
    }

    fun getAllScoresFlow() = dao.getAllOrderedByScore()

    private fun computeScore(trackers: Int, piiFields: Int, criticalHits: Int): Int {
        var score = 100
        score -= (trackers * 20).coerceAtMost(60)
        score -= (piiFields * 5).coerceAtMost(30)
        score -= criticalHits * 15
        return score.coerceIn(0, 100)
    }

    private fun toGrade(score: Int) = when {
        score >= 90 -> "A+"
        score >= 80 -> "A"
        score >= 65 -> "B"
        score >= 50 -> "C"
        score >= 35 -> "D"
        else        -> "F"
    }
}
