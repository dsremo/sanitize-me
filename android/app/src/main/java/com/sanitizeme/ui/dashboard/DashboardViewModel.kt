package com.sanitizeme.ui.dashboard

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.sanitizeme.identity.PasswordVault
import com.sanitizeme.identity.RotationScheduler
import com.sanitizeme.identity.TempEmailManager
import com.sanitizeme.monitor.TrafficLogger
import com.sanitizeme.sanitizer.BlocklistManager
import com.sanitizeme.sanitizer.SanitizationEngine
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch

class DashboardViewModel(app: Application) : AndroidViewModel(app) {

    private val trafficLogger  = TrafficLogger(app)
    private val vault          = PasswordVault(app)
    private val tempEmailMgr   = TempEmailManager()
    private val blocklistMgr   = BlocklistManager(app)
    private val rotationSched  = RotationScheduler(app)

    private val _vpnActive = MutableStateFlow(false)
    val vpnActive = _vpnActive.asStateFlow()

    private val _sanitizationMode = MutableStateFlow("MASK")
    val sanitizationMode = _sanitizationMode.asStateFlow()

    val sanitizedCount: StateFlow<Int> = trafficLogger.countSanitizedFlow()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0)

    val blockedCount: StateFlow<Int> = trafficLogger.countBlockedFlow()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0)

    private val _statusMessage = MutableStateFlow<String?>(null)
    val statusMessage = _statusMessage.asStateFlow()

    fun setVpnActive(active: Boolean) { _vpnActive.value = active }

    fun setMode(mode: String) {
        _sanitizationMode.value = mode
        // Persist to SharedPreferences for VPN service to read
        getApplication<Application>()
            .getSharedPreferences("sanitize_prefs", 0)
            .edit().putString("mode", mode).apply()
    }

    fun generateTempEmail() = viewModelScope.launch {
        try {
            _statusMessage.value = "Creating temp inbox..."
            val inbox = tempEmailMgr.createInbox()
            _statusMessage.value = "Inbox ready: ${inbox.address}"
        } catch (e: Exception) {
            _statusMessage.value = "Failed: ${e.message}"
        }
    }

    fun generatePassword() = viewModelScope.launch {
        val pwd = vault.generateStrongPassword()
        _statusMessage.value = "Generated: $pwd"
    }

    fun rotatePasswords() = viewModelScope.launch {
        _statusMessage.value = "Checking accounts due for rotation..."
        rotationSched.schedulePasswordRotation(0) // trigger now
        _statusMessage.value = "Rotation job queued"
    }

    fun runBreachScan() = viewModelScope.launch {
        _statusMessage.value = "Running breach scan..."
        // BreachScanWorker triggered via WorkManager
        rotationSched.triggerImmediateRotation("all")
        _statusMessage.value = "Scan running in background"
    }

    fun refreshBlocklist() = viewModelScope.launch {
        _statusMessage.value = "Refreshing blocklist..."
        blocklistMgr.refreshFromRemote()
        val stats = blocklistMgr.getStats()
        _statusMessage.value = "Blocklist updated: ${stats.totalBlocked} domains"
    }
}
