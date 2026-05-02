package com.sanitizeme.ui.settings

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel

@Composable
fun SettingsScreen(vm: SettingsViewModel = viewModel()) {
    val blockAds by vm.blockAds.collectAsState()
    val blockTrackers by vm.blockTrackers.collectAsState()
    val stripHeaders by vm.stripHeaders.collectAsState()
    val mitmEnabled by vm.mitmEnabled.collectAsState()
    val rotationDays by vm.rotationDays.collectAsState()
    val hibpApiKey by vm.hibpApiKey.collectAsState()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp)
    ) {
        Text("Settings", fontWeight = FontWeight.Bold, fontSize = 20.sp)
        Spacer(Modifier.height(16.dp))

        SettingsSection("Network Sanitization") {
            SwitchSetting("Block Ad Networks", "Stop traffic to known ad servers", blockAds) {
                vm.setBlockAds(it)
            }
            SwitchSetting("Block Trackers", "Block analytics and telemetry domains", blockTrackers) {
                vm.setBlockTrackers(it)
            }
            SwitchSetting("Strip Tracking Headers", "Remove X-Device-ID, IDFA, Cookie headers", stripHeaders) {
                vm.setStripHeaders(it)
            }
            SwitchSetting("HTTPS Interception (MitM)", "Decrypt and sanitize HTTPS traffic\nRequires CA cert installed", mitmEnabled) {
                vm.setMitmEnabled(it)
            }
        }

        Spacer(Modifier.height(8.dp))

        SettingsSection("Identity Rotation") {
            SliderSetting(
                label = "Password rotation interval",
                value = rotationDays.toFloat(),
                range = 7f..90f,
                steps = 10,
                display = "$rotationDays days"
            ) { vm.setRotationDays(it.toInt()) }
        }

        Spacer(Modifier.height(8.dp))

        SettingsSection("Breach Monitoring") {
            var keyDraft by remember { mutableStateOf(hibpApiKey) }
            OutlinedTextField(
                value = keyDraft,
                onValueChange = { keyDraft = it },
                label = { Text("HaveIBeenPwned API Key") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                trailingIcon = {
                    IconButton(onClick = { vm.setHibpApiKey(keyDraft) }) {
                        Icon(Icons.Default.Save, "Save")
                    }
                }
            )
            Spacer(Modifier.height(4.dp))
            Text(
                "Required for email breach checking. Get a key at haveibeenpwned.com",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }

        Spacer(Modifier.height(8.dp))

        SettingsSection("CA Certificate") {
            Text(
                "To intercept HTTPS traffic you must install the local CA cert on your device.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(8.dp))
            Button(onClick = { vm.exportCaCert() }, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Default.Download, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text("Export CA Certificate")
            }
            Spacer(Modifier.height(4.dp))
            OutlinedButton(onClick = { vm.openCertInstallGuide() }, modifier = Modifier.fillMaxWidth()) {
                Text("How to install CA cert")
            }
        }

        Spacer(Modifier.height(8.dp))

        SettingsSection("Data") {
            OutlinedButton(
                onClick = { vm.clearTrafficLogs() },
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = MaterialTheme.colorScheme.error
                )
            ) {
                Icon(Icons.Default.DeleteForever, null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text("Clear All Traffic Logs")
            }
        }
    }
}

@Composable
private fun SettingsSection(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
                color = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}

@Composable
private fun SwitchSetting(title: String, subtitle: String, checked: Boolean, onToggle: (Boolean) -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.Medium)
            Text(subtitle, style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = checked, onCheckedChange = onToggle)
    }
}

@Composable
private fun SliderSetting(
    label: String, value: Float, range: ClosedFloatingPointRange<Float>,
    steps: Int, display: String, onChange: (Float) -> Unit
) {
    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label, modifier = Modifier.weight(1f), fontWeight = FontWeight.Medium)
            Text(display, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.SemiBold)
        }
        Slider(value = value, onValueChange = onChange, valueRange = range, steps = steps)
    }
}
