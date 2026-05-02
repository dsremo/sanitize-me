package com.sanitizeme.monitor

import android.content.Context
import android.util.Log
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import okhttp3.Request
import java.security.SecureRandom
import java.util.concurrent.TimeUnit

/**
 * Behavioral Noise Injector.
 *
 * Periodically fires background HTTP requests to random innocuous sites,
 * searches random terms, and simulates varied browsing patterns.
 *
 * Effect: pollutes tracker profiles. Advertisers see a user who "interests" span
 * gardening, tax law, vintage motorcycles, and quantum physics — making behavioral
 * segmentation useless. The real signal drowns in noise.
 *
 * Inspired by TrackMeNot (Mozilla) and AdNauseam.
 *
 * IMPORTANT: All requests are protected by the VPN — they carry sanitized headers
 * and no real device identifiers.
 */
class NoiseInjector(private val context: Context) {

    companion object {
        private const val TAG = "NoiseInjector"
    }

    private val random = SecureRandom()
    private var injectorJob: Job? = null

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .callTimeout(15, TimeUnit.SECONDS)
        .build()

    // ── Noise corpus: deliberately diverse to confuse profilers ──────────────

    private val searchTerms = listOf(
        // Conflicting interests to confuse ad targeting
        "buy electric car", "vintage horse saddle", "corporate tax filing",
        "baby nursery decor", "cryptocurrency day trading", "organic vegetable garden",
        "luxury yacht charter", "budget backpacking southeast asia",
        "how to retire early", "quantum computing tutorial",
        "wedding photographer", "divorce lawyer near me",
        "vegan protein powder", "best steakhouse dinner",
        "home gym equipment", "physiotherapy exercises",
        "learn piano online", "heavy metal guitar tabs",
        "python machine learning", "antique furniture restoration",
        "immigration visa application", "local school enrollment",
        "solar panel installation", "coal fired power plant",
        "cat adoption center", "doberman guard dog training"
    )

    private val innocuousDomains = listOf(
        "www.wikipedia.org", "www.bbc.com", "www.reuters.com",
        "www.nationalgeographic.com", "www.smithsonianmag.com",
        "stackoverflow.com", "www.imdb.com", "www.goodreads.com",
        "www.merriam-webster.com", "www.britannica.com",
        "www.sciencedirect.com", "www.nature.com"
    )

    // ── Control ───────────────────────────────────────────────────────────────

    fun start(intervalSeconds: Long = 120) {
        if (injectorJob?.isActive == true) return
        Log.i(TAG, "Noise injection started (interval: ${intervalSeconds}s)")

        injectorJob = CoroutineScope(Dispatchers.IO + SupervisorJob()).launch {
            while (isActive) {
                // Random jitter: ±30% of interval to avoid detectable patterns
                val jitter = (intervalSeconds * 0.3 * (random.nextDouble() - 0.5)).toLong()
                delay((intervalSeconds + jitter) * 1000)
                injectNoise()
            }
        }
    }

    fun stop() {
        injectorJob?.cancel()
        injectorJob = null
        Log.i(TAG, "Noise injection stopped")
    }

    fun isRunning() = injectorJob?.isActive == true

    // ── Injection logic ───────────────────────────────────────────────────────

    private suspend fun injectNoise() = withContext(Dispatchers.IO) {
        val mode = random.nextInt(3)
        when (mode) {
            0 -> simulateSearch()
            1 -> simulateBrowse()
            2 -> simulateMixedSession()
        }
    }

    /** Simulates a Google/DuckDuckGo search for a random term */
    private suspend fun simulateSearch() {
        val term = searchTerms[random.nextInt(searchTerms.size)]
        val encoded = term.replace(" ", "+")
        val engines = listOf(
            "https://www.google.com/search?q=$encoded",
            "https://duckduckgo.com/?q=$encoded",
            "https://www.bing.com/search?q=$encoded"
        )
        val url = engines[random.nextInt(engines.size)]
        try {
            get(url)
            Log.d(TAG, "Noise search: $term")
        } catch (e: Exception) {
            Log.d(TAG, "Noise search failed (expected): ${e.message}")
        }
    }

    /** Visits a random informational site to simulate organic browsing */
    private suspend fun simulateBrowse() {
        val domain = innocuousDomains[random.nextInt(innocuousDomains.size)]
        try {
            get("https://$domain")
            Log.d(TAG, "Noise browse: $domain")
        } catch (e: Exception) {}
    }

    /** Mixed: search + visit 2-3 result pages (simulates real session) */
    private suspend fun simulateMixedSession() {
        simulateSearch()
        delay((2000 + random.nextInt(3000)).toLong())
        simulateBrowse()
        delay((1500 + random.nextInt(2000)).toLong())
        simulateBrowse()
    }

    private fun get(url: String) {
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", randomUserAgent())
            .header("Accept-Language", randomLanguage())
            .build()
        client.newCall(req).execute().close()
    }

    private fun randomUserAgent(): String {
        val agents = listOf(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/124.0 Mobile Safari/537.36",
            "Mozilla/5.0 (Linux; Android 13; Samsung Galaxy S23) AppleWebKit/537.36 Chrome/123.0 Mobile Safari/537.36",
            "Mozilla/5.0 (Linux; Android 12; OnePlus 11) AppleWebKit/537.36 Chrome/122.0 Mobile Safari/537.36",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 Version/17.4 Mobile Safari/604.1"
        )
        return agents[random.nextInt(agents.size)]
    }

    private fun randomLanguage(): String {
        val langs = listOf("en-US,en;q=0.9", "en-IN,en;q=0.9,hi;q=0.8", "en-GB,en;q=0.9")
        return langs[random.nextInt(langs.size)]
    }
}
