package com.sanitizeme.ui.traffic

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.sanitizeme.monitor.TrafficEvent
import com.sanitizeme.monitor.TrafficLogger
import kotlinx.coroutines.flow.*

class TrafficViewModel(app: Application) : AndroidViewModel(app) {

    private val logger = TrafficLogger(app)
    private val _filter = MutableStateFlow("ALL")
    val filter = _filter.asStateFlow()

    val events: StateFlow<List<TrafficEvent>> = _filter.flatMapLatest { f ->
        if (f == "ALL") logger.getRecentFlow()
        else logger.getRecentFlow().map { list -> list.filter { it.type == f } }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    fun setFilter(type: String) { _filter.value = type }
}
