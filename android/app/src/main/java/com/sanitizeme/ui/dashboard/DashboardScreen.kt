package com.sanitizeme.ui.dashboard

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel

@Composable
fun DashboardScreen(
    onStartVpn: () -> Unit,
    onStopVpn: () -> Unit,
    vm: DashboardViewModel = viewModel()
) {
    val vpnActive by vm.vpnActive.collectAsStateWithLifecycle()
    val sanitizedCount by vm.sanitizedCount.collectAsStateWithLifecycle()
    val blockedCount by vm.blockedCount.collectAsStateWithLifecycle()
    val mode by vm.sanitizationMode.collectAsStateWithLifecycle()

    val shieldColor by animateColorAsState(
        targetValue = if (vpnActive) Color(0xFF00C853) else Color(0xFFB0BEC5),
        animationSpec = tween(600), label = "shield"
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Spacer(Modifier.height(24.dp))

        // ── Big Shield Toggle ────────────────────────────────────────────────
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .size(160.dp)
                .clip(CircleShape)
                .background(shieldColor.copy(alpha = 0.12f))
                .border(3.dp, shieldColor, CircleShape)
                .clickable {
                    if (vpnActive) { onStopVpn(); vm.setVpnActive(false) }
                    else           { onStartVpn(); vm.setVpnActive(true) }
                }
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Icon(
                    imageVector = Icons.Default.Security,
                    contentDescription = "VPN Toggle",
                    tint = shieldColor,
                    modifier = Modifier.size(64.dp)
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    text = if (vpnActive) "ACTIVE" else "TAP TO PROTECT",
                    color = shieldColor,
                    fontWeight = FontWeight.Bold,
                    fontSize = 12.sp
                )
            }
        }

        Spacer(Modifier.height(8.dp))

        Text(
            text = if (vpnActive) "Privacy VPN is running" else "VPN stopped — traffic unprotected",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        Spacer(Modifier.height(24.dp))

        // ── Stats Row ────────────────────────────────────────────────────────
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            StatCard(
                modifier = Modifier.weight(1f),
                icon = Icons.Default.CleaningServices,
                value = sanitizedCount.toString(),
                label = "Sanitized",
                color = Color(0xFF1565C0)
            )
            StatCard(
                modifier = Modifier.weight(1f),
                icon = Icons.Default.Block,
                value = blockedCount.toString(),
                label = "Blocked",
                color = Color(0xFFC62828)
            )
        }

        Spacer(Modifier.height(12.dp))

        // ── Mode Selector ────────────────────────────────────────────────────
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text("Sanitization Mode", fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ModeChip("Mask", mode == "MASK") { vm.setMode("MASK") }
                    ModeChip("Poison", mode == "POISON") { vm.setMode("POISON") }
                }
                Spacer(Modifier.height(4.dp))
                Text(
                    text = if (mode == "MASK")
                        "Replaces PII with *** before it leaves your device"
                    else
                        "Sends convincing fake data — poisons advertiser profiles",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        // ── Quick Actions ────────────────────────────────────────────────────
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text("Quick Actions", fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))
                QuickAction(Icons.Default.Email,   "Get Temp Email")    { vm.generateTempEmail() }
                QuickAction(Icons.Default.Key,      "Generate Password") { vm.generatePassword() }
                QuickAction(Icons.Default.Refresh,  "Rotate All Passwords") { vm.rotatePasswords() }
                QuickAction(Icons.Default.BugReport,"Run Breach Scan")  { vm.runBreachScan() }
                QuickAction(Icons.Default.Update,   "Refresh Blocklist") { vm.refreshBlocklist() }
            }
        }

        Spacer(Modifier.height(16.dp))
    }
}

@Composable
private fun StatCard(
    modifier: Modifier,
    icon: ImageVector,
    value: String,
    label: String,
    color: Color
) {
    Card(modifier = modifier) {
        Column(
            modifier = Modifier.padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Icon(icon, contentDescription = label, tint = color, modifier = Modifier.size(28.dp))
            Spacer(Modifier.height(4.dp))
            Text(value, fontWeight = FontWeight.Bold, fontSize = 22.sp, color = color)
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun ModeChip(label: String, selected: Boolean, onClick: () -> Unit) {
    FilterChip(selected = selected, onClick = onClick, label = { Text(label) })
}

@Composable
private fun QuickAction(icon: ImageVector, label: String, onClick: () -> Unit) {
    TextButton(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        contentPadding = PaddingValues(vertical = 4.dp)
    ) {
        Icon(icon, contentDescription = label, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(8.dp))
        Text(label, modifier = Modifier.weight(1f))
        Icon(Icons.Default.ChevronRight, contentDescription = null)
    }
}
