package com.sanitizeme.sanitizer

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.URL

/**
 * Manages tracker/ad-network domain blocklists.
 * Bundled list is loaded from assets; can be refreshed from remote sources.
 *
 * Sources:
 *   - EasyList
 *   - EasyPrivacy
 *   - Peter Lowe's Ad and tracking server list
 *   - StevenBlack hosts
 */
class BlocklistManager(private val context: Context) {

    companion object {
        private const val TAG = "BlocklistManager"
        private const val PREFS = "blocklist_prefs"
        private const val KEY_LAST_UPDATE = "last_update"

        // Remote blocklist sources (hosts-file format)
        private val REMOTE_SOURCES = listOf(
            "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
            "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=hosts&showintro=0"
        )
    }

    // In-memory set for O(1) lookups
    private val blockedDomains = mutableSetOf<String>()
    private val allowedDomains = mutableSetOf<String>()   // User whitelist

    // Known tracker domains (hardcoded critical set — always active)
    private val coreTrackers = setOf(
        // Google advertising / analytics
        "googleadservices.com", "googlesyndication.com", "doubleclick.net",
        "google-analytics.com", "googletagmanager.com", "googletagservices.com",
        "adservice.google.com", "pagead2.googlesyndication.com",

        // Facebook / Meta
        "graph.facebook.com", "connect.facebook.net",
        "an.facebook.com", "pixel.facebook.com",
        "analytics.facebook.com", "graph.instagram.com",

        // Amazon advertising
        "aax-us-east.amazon-adsystem.com", "amazon-adsystem.com",

        // Twitter/X analytics
        "analytics.twitter.com", "ads-twitter.com", "t.co",

        // General trackers
        "scorecardresearch.com", "comscore.com",
        "omtrdc.net", "2o7.net",                           // Adobe Analytics
        "quantserve.com", "quantcount.com",
        "mixpanel.com", "amplitude.com",
        "segment.com", "segment.io",
        "appsflyer.com", "adjust.com", "branch.io",
        "kochava.com", "singular.net",                     // Mobile attribution
        "moatads.com", "adsafeprotected.com",
        "criteo.com", "criteo.net",
        "outbrain.com", "taboola.com",
        "adnxs.com",                                       // AppNexus / Xandr
        "openx.net", "openx.com",
        "pubmatic.com", "rubiconproject.com",
        "spotxchange.com", "spotx.tv",
        "mopub.com", "inmobi.com",
        "unity3d.com", "unityads.unity3d.com",            // Unity Ads
        "ironsrc.com", "supersonic.com",
        "chartboost.com", "vungle.com", "applovin.com",
        "flurry.com",                                      // Yahoo Analytics
        "newrelic.com", "nr-data.net",
        "sentry.io", "bugsnag.com",                       // Crash reporters (contain device info)
        "clevertap.com", "webengage.com",                 // India push/analytics
        "moengage.com", "netcore.co.in"
    )

    init {
        // Load core blocklist immediately
        blockedDomains.addAll(coreTrackers)
        // Load bundled asset list
        loadBundledList()
    }

    fun isBlocked(host: String): Boolean {
        if (allowedDomains.contains(host)) return false
        val clean = host.lowercase().trimStart('.')
        return blockedDomains.contains(clean) ||
                blockedDomains.any { clean.endsWith(".$it") }
    }

    fun allowDomain(domain: String) {
        allowedDomains.add(domain.lowercase())
        Log.i(TAG, "Whitelisted: $domain")
    }

    fun blockDomain(domain: String) {
        blockedDomains.add(domain.lowercase())
    }

    fun getStats(): BlocklistStats = BlocklistStats(
        totalBlocked = blockedDomains.size,
        coreTrackers = coreTrackers.size,
        userAllowed = allowedDomains.size
    )

    private fun loadBundledList() {
        try {
            context.assets.open("blocklist.txt").use { stream ->
                BufferedReader(InputStreamReader(stream)).forEachLine { line ->
                    val clean = line.trim().lowercase()
                    if (clean.isNotEmpty() && !clean.startsWith('#')) {
                        // Handle both plain domain and hosts-file format (0.0.0.0 domain)
                        val domain = if (clean.contains(' ')) {
                            clean.split("\\s+".toRegex()).getOrNull(1) ?: return@forEachLine
                        } else clean
                        if (domain != "localhost" && domain != "0.0.0.0") {
                            blockedDomains.add(domain)
                        }
                    }
                }
            }
            Log.i(TAG, "Loaded bundled blocklist: ${blockedDomains.size} domains")
        } catch (e: Exception) {
            Log.w(TAG, "No bundled blocklist asset found, using core trackers only")
        }
    }

    /** Fetch fresh blocklists from remote sources. Call from background worker. */
    suspend fun refreshFromRemote() = withContext(Dispatchers.IO) {
        var added = 0
        REMOTE_SOURCES.forEach { source ->
            try {
                URL(source).openStream().use { stream ->
                    BufferedReader(InputStreamReader(stream)).forEachLine { line ->
                        val clean = line.trim().lowercase()
                        if (clean.isNotEmpty() && !clean.startsWith('#')) {
                            val parts = clean.split("\\s+".toRegex())
                            val domain = if (parts.size >= 2) parts[1] else parts[0]
                            if (domain.isNotEmpty() && domain != "localhost" && !blockedDomains.contains(domain)) {
                                blockedDomains.add(domain)
                                added++
                            }
                        }
                    }
                }
                Log.i(TAG, "Refreshed from $source")
            } catch (e: Exception) {
                Log.e(TAG, "Failed to refresh from $source: ${e.message}")
            }
        }
        Log.i(TAG, "Blocklist refresh complete. Added $added new domains. Total: ${blockedDomains.size}")

        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putLong(KEY_LAST_UPDATE, System.currentTimeMillis())
            .apply()
    }

    data class BlocklistStats(
        val totalBlocked: Int,
        val coreTrackers: Int,
        val userAllowed: Int
    )
}
