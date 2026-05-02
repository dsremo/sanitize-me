package com.sanitizeme.ui.settings

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.sanitizeme.SanitizeApp
import com.sanitizeme.monitor.TrafficDatabase
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File

class SettingsViewModel(app: Application) : AndroidViewModel(app) {

    private val prefs = app.getSharedPreferences("sanitize_prefs", 0)

    private val _blockAds      = MutableStateFlow(prefs.getBoolean("block_ads", true))
    private val _blockTrackers = MutableStateFlow(prefs.getBoolean("block_trackers", true))
    private val _stripHeaders  = MutableStateFlow(prefs.getBoolean("strip_headers", true))
    private val _mitmEnabled   = MutableStateFlow(prefs.getBoolean("mitm_enabled", false))
    private val _rotationDays  = MutableStateFlow(prefs.getInt("rotation_days", 30))
    private val _hibpApiKey    = MutableStateFlow(prefs.getString("hibp_api_key", "") ?: "")

    val blockAds      = _blockAds.asStateFlow()
    val blockTrackers = _blockTrackers.asStateFlow()
    val stripHeaders  = _stripHeaders.asStateFlow()
    val mitmEnabled   = _mitmEnabled.asStateFlow()
    val rotationDays  = _rotationDays.asStateFlow()
    val hibpApiKey    = _hibpApiKey.asStateFlow()

    fun setBlockAds(v: Boolean)      { _blockAds.value = v;      prefs.edit().putBoolean("block_ads", v).apply() }
    fun setBlockTrackers(v: Boolean) { _blockTrackers.value = v;  prefs.edit().putBoolean("block_trackers", v).apply() }
    fun setStripHeaders(v: Boolean)  { _stripHeaders.value = v;   prefs.edit().putBoolean("strip_headers", v).apply() }
    fun setMitmEnabled(v: Boolean)   { _mitmEnabled.value = v;    prefs.edit().putBoolean("mitm_enabled", v).apply() }
    fun setRotationDays(days: Int)   { _rotationDays.value = days; prefs.edit().putInt("rotation_days", days).apply() }
    fun setHibpApiKey(key: String)   { _hibpApiKey.value = key;   prefs.edit().putString("hibp_api_key", key).apply() }

    fun exportCaCert() {
        try {
            val ca = SanitizeApp.instance.certificateAuthority
            val pem = ca.exportCaCertPem()
            val file = File(getApplication<Application>().cacheDir, "sanitizeme_ca.crt")
            file.writeText(pem)

            val uri: Uri = FileProvider.getUriForFile(
                getApplication(),
                "${getApplication<Application>().packageName}.fileprovider",
                file
            )
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/x-x509-ca-cert")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            getApplication<Application>().startActivity(intent)
        } catch (e: Exception) {
            // Surface to UI via snackbar in production
        }
    }

    fun openCertInstallGuide() {
        val intent = Intent(Intent.ACTION_VIEW,
            Uri.parse("https://support.google.com/pixelphone/answer/2844832"))
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        getApplication<Application>().startActivity(intent)
    }

    fun clearTrafficLogs() = viewModelScope.launch {
        TrafficDatabase.get(getApplication()).trafficEventDao()
            .pruneOlderThan(System.currentTimeMillis() + 1) // purge everything
    }
}
