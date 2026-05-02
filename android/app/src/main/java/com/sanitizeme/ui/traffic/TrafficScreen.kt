package com.sanitizeme.ui.traffic

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Block
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.CleaningServices
import androidx.compose.material.icons.filled.NetworkCheck
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.sanitizeme.monitor.TrafficEvent
import java.text.SimpleDateFormat
import java.util.*

@Composable
fun TrafficScreen(vm: TrafficViewModel = viewModel()) {
    val events by vm.events.collectAsStateWithLifecycle()
    val filter by vm.filter.collectAsStateWithLifecycle()

    Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
        Text("Traffic Monitor", fontWeight = FontWeight.Bold, fontSize = 20.sp)
        Spacer(Modifier.height(8.dp))

        // Filter chips
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("ALL", "SANITIZED", "BLOCKED", "INTERCEPTED").forEach { type ->
                FilterChip(
                    selected = filter == type,
                    onClick = { vm.setFilter(type) },
                    label = { Text(type, fontSize = 11.sp) }
                )
            }
        }

        Spacer(Modifier.height(8.dp))

        if (events.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.NetworkCheck, null, modifier = Modifier.size(48.dp),
                        tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("No traffic events yet", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("Start the VPN to monitor traffic",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(events, key = { it.id }) { event ->
                    TrafficEventCard(event)
                }
            }
        }
    }
}

@Composable
private fun TrafficEventCard(event: TrafficEvent) {
    val (icon, color, bg) = when (event.type) {
        "BLOCKED"     -> Triple(Icons.Default.Block,           Color(0xFFC62828), Color(0xFFFFEBEE))
        "SANITIZED"   -> Triple(Icons.Default.CleaningServices, Color(0xFF1565C0), Color(0xFFE3F2FD))
        "INTERCEPTED" -> Triple(Icons.Default.NetworkCheck,     Color(0xFFE65100), Color(0xFFFFF3E0))
        else          -> Triple(Icons.Default.CheckCircle,      Color(0xFF2E7D32), Color(0xFFE8F5E9))
    }

    Card(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.padding(12.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                modifier = Modifier.size(36.dp).background(bg, androidx.compose.foundation.shape.CircleShape),
                contentAlignment = Alignment.Center
            ) {
                Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(20.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(event.host, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(event.type, fontSize = 11.sp, color = color, fontWeight = FontWeight.SemiBold)
                    if (event.fieldsStripped > 0) {
                        Text("${event.fieldsStripped} fields stripped", fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (event.note.isNotBlank()) {
                    Text(event.note, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            Text(
                formatTime(event.timestamp),
                fontSize = 10.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

private fun formatTime(ts: Long): String =
    SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date(ts))
