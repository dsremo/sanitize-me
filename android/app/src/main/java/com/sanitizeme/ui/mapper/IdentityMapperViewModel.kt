package com.sanitizeme.ui.mapper

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.sanitizeme.identity.IdentityMapper
import com.sanitizeme.identity.IdentityMapping
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch

class IdentityMapperViewModel(app: Application) : AndroidViewModel(app) {

    private val mapper = IdentityMapper(app)
    private val prefs  = app.getSharedPreferences("sanitize_prefs", 0)

    val mappings: StateFlow<List<IdentityMapping>> = mapper.getAllMappingsFlow()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    private val _realEmail = MutableStateFlow(prefs.getString("real_email", "") ?: "")
    val realEmail = _realEmail.asStateFlow()

    private val _providerConfigured = MutableStateFlow(
        prefs.getString("simplelogin_key", "")?.isNotBlank() == true ||
        prefs.getString("anonaddy_key", "")?.isNotBlank() == true
    )
    val providerConfigured = _providerConfigured.asStateFlow()

    fun createAlias(serviceLabel: String, serviceHost: String) = viewModelScope.launch {
        val realEmail = prefs.getString("real_email", "") ?: ""
        mapper.createAliasFor(realEmail, serviceHost, serviceLabel)
    }

    fun burnAlias(mapping: IdentityMapping) = viewModelScope.launch {
        mapper.burnAlias(mapping)
    }

    fun configureProvider(slKey: String, aaKey: String, email: String) {
        if (slKey.isNotBlank()) mapper.configureSimpleLogin(slKey)
        if (aaKey.isNotBlank()) mapper.configureAnonAddy(aaKey)
        if (email.isNotBlank()) {
            prefs.edit().putString("real_email", email).apply()
            _realEmail.value = email
        }
        _providerConfigured.value = slKey.isNotBlank() || aaKey.isNotBlank()
    }
}
