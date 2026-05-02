package com.sanitizeme.ui.identity

import android.app.Application
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.sanitizeme.identity.PasswordVault
import com.sanitizeme.identity.TempEmailManager
import com.sanitizeme.identity.VaultEntry
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch

class IdentityViewModel(app: Application) : AndroidViewModel(app) {

    private val vault = PasswordVault(app)
    private val tempEmailMgr = TempEmailManager()

    val entries: StateFlow<List<VaultEntry>> = vault.getAllFlow()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    private val _currentTempEmail = MutableStateFlow<String?>(null)
    val currentTempEmail = _currentTempEmail.asStateFlow()

    private var currentInbox: TempEmailManager.TempInbox? = null

    private val _generatedPassword = MutableStateFlow<String?>(null)
    val generatedPassword = _generatedPassword.asStateFlow()

    fun generateTempEmail() = viewModelScope.launch {
        try {
            val inbox = tempEmailMgr.createInbox()
            currentInbox = inbox
            _currentTempEmail.value = inbox.address
        } catch (e: Exception) {
            _currentTempEmail.value = "Error: ${e.message}"
        }
    }

    fun checkInbox() = viewModelScope.launch {
        val inbox = currentInbox ?: return@launch
        tempEmailMgr.fetchMessages(inbox) // Results would be shown in a separate sheet
    }

    fun destroyInbox() = viewModelScope.launch {
        currentInbox?.let {
            tempEmailMgr.destroyInbox(it)
            currentInbox = null
            _currentTempEmail.value = null
        }
    }

    fun generatePassword() {
        _generatedPassword.value = vault.generateStrongPassword()
    }

    fun copyPassword() {
        val pwd = _generatedPassword.value ?: return
        val clipboard = getApplication<Application>()
            .getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("password", pwd))
    }

    fun storeCredential(label: String, service: String, email: String, password: String) =
        viewModelScope.launch {
            vault.store(label, service, email, password)
        }

    fun deleteEntry(entry: VaultEntry) = viewModelScope.launch {
        vault.delete(entry)
    }
}
