package com.sanitizeme.ui.mapper

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.sanitizeme.identity.IdentityMapping

/**
 * Identity Mapper Screen.
 *
 * Shows the user's ONE real email mapped to MANY per-service aliases.
 * Visual: a hub-and-spoke diagram where the real email is the hub
 * and each alias is a spoke pointing to a different service.
 *
 *          ┌────────────────────┐
 *          │  you@gmail.com     │  ← Your real email (never exposed)
 *          └────────┬───────────┘
 *          ┌────────┼────────────────────────┐
 *          ▼        ▼                        ▼
 *    fb_9p2m@sl  amzn_x1q@sl         netflix_3k@sl
 *    Facebook    Amazon               Netflix
 */
@Composable
fun IdentityMapperScreen(vm: IdentityMapperViewModel = viewModel()) {
    val mappings by vm.mappings.collectAsStateWithLifecycle()
    val realEmail by vm.realEmail.collectAsStateWithLifecycle()
    val providerConfigured by vm.providerConfigured.collectAsStateWithLifecycle()
    var showAddDialog by remember { mutableStateOf(false) }
    var showConfigDialog by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {

        // ── Header ───────────────────────────────────────────────────────────
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Identity Mapper", fontWeight = FontWeight.Bold, fontSize = 20.sp)
                Text("One email → many aliases. Real email never reaches any service.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            IconButton(onClick = { showConfigDialog = true }) {
                Icon(Icons.Default.Settings, "Configure provider")
            }
            IconButton(onClick = { showAddDialog = true }) {
                Icon(Icons.Default.Add, "Add mapping")
            }
        }

        Spacer(Modifier.height(12.dp))

        // ── Real Email Hub ────────────────────────────────────────────────────
        if (realEmail.isNotBlank()) {
            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = Color(0xFF1A237E).copy(alpha = 0.2f))
            ) {
                Row(modifier = Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier.size(48.dp).background(Color(0xFF1565C0), CircleShape),
                        contentAlignment = Alignment.Center
                    ) { Icon(Icons.Default.Person, null, tint = Color.White, modifier = Modifier.size(28.dp)) }
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text("Your Protected Identity", fontSize = 11.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(realEmail, fontWeight = FontWeight.Bold,
                            fontFamily = FontFamily.Monospace, fontSize = 14.sp)
                        Text("${mappings.size} active aliases — real email never sent to any service",
                            fontSize = 11.sp, color = Color(0xFF81C784))
                    }
                }
            }
        } else {
            Card(modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.3f))) {
                Row(modifier = Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Warning, null, tint = MaterialTheme.colorScheme.error)
                    Spacer(Modifier.width(8.dp))
                    Column {
                        Text("Real email not configured", fontWeight = FontWeight.SemiBold)
                        Text("Go to Settings → set your real email to protect",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }

        // ── Provider warning ──────────────────────────────────────────────────
        if (!providerConfigured) {
            Spacer(Modifier.height(8.dp))
            OutlinedCard(modifier = Modifier.fillMaxWidth()) {
                Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Info, null, tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Column {
                        Text("No alias provider configured", fontSize = 12.sp, fontWeight = FontWeight.Medium)
                        Text("Configure SimpleLogin or AnonAddy for real forwarding aliases.\n" +
                                "Without a provider, disposable mail.tm addresses are used (no forwarding).",
                            fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        TextButton(onClick = { showConfigDialog = true }, contentPadding = PaddingValues(0.dp)) {
                            Text("Configure Now →", fontSize = 11.sp)
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(12.dp))

        // ── Alias List ────────────────────────────────────────────────────────
        if (mappings.isEmpty()) {
            Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.AlternateEmail, null,
                        modifier = Modifier.size(48.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    Text("No aliases created yet", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("Create an alias per service to compartmentalize your identity",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    Button(onClick = { showAddDialog = true }) { Text("Create First Alias") }
                }
            }
        } else {
            Text("Active Aliases (${mappings.count { it.active }})",
                fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
            Spacer(Modifier.height(6.dp))
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(mappings, key = { it.id }) { mapping ->
                    AliasMappingCard(mapping,
                        onBurn = { vm.burnAlias(mapping) }
                    )
                }
            }
        }
    }

    if (showAddDialog) {
        CreateAliasDialog(
            onDismiss = { showAddDialog = false },
            onCreate = { label, host ->
                vm.createAlias(label, host)
                showAddDialog = false
            }
        )
    }

    if (showConfigDialog) {
        ProviderConfigDialog(
            onDismiss = { showConfigDialog = false },
            onSave = { slKey, aaKey, email ->
                vm.configureProvider(slKey, aaKey, email)
                showConfigDialog = false
            }
        )
    }
}

@Composable
private fun AliasMappingCard(mapping: IdentityMapping, onBurn: () -> Unit) {
    val burnedColor = Color(0xFFB71C1C)
    val activeColor = Color(0xFF1565C0)
    val color = if (mapping.active) activeColor else burnedColor

    Card(modifier = Modifier.fillMaxWidth()) {
        Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            // Arrow indicator
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(8.dp).background(color, CircleShape))
                Spacer(Modifier.height(2.dp))
                Box(Modifier.size(1.dp).height(16.dp).background(color))
                Spacer(Modifier.height(2.dp))
                Icon(Icons.Default.ArrowDownward, null, tint = color, modifier = Modifier.size(10.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(mapping.serviceLabel, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                    Spacer(Modifier.width(6.dp))
                    Text(mapping.serviceHost, fontSize = 11.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Spacer(Modifier.height(2.dp))
                Text(mapping.aliasEmail,
                    fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = color)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(mapping.provider, fontSize = 10.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (!mapping.active) {
                        Text("BURNED", fontSize = 10.sp, color = burnedColor,
                            fontWeight = FontWeight.Bold)
                    }
                }
            }
            if (mapping.active) {
                IconButton(onClick = onBurn) {
                    Icon(Icons.Default.LocalFireDepartment, "Burn alias",
                        tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(20.dp))
                }
            }
        }
    }
}

@Composable
private fun CreateAliasDialog(onDismiss: () -> Unit, onCreate: (String, String) -> Unit) {
    var label by remember { mutableStateOf("") }
    var host by remember { mutableStateOf("") }

    AlertDialog(onDismissRequest = onDismiss,
        title = { Text("Create Alias Mapping") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("A new alias email will be created for this service. " +
                        "Your real email is substituted automatically for all traffic to this host.",
                    style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(value = label, onValueChange = { label = it },
                    label = { Text("Service name (e.g. Netflix)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = host, onValueChange = { host = it },
                    label = { Text("Host (e.g. netflix.com)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            Button(onClick = { if (label.isNotBlank() && host.isNotBlank()) onCreate(label, host) }) {
                Text("Create Alias")
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun ProviderConfigDialog(
    onDismiss: () -> Unit,
    onSave: (slKey: String, aaKey: String, email: String) -> Unit
) {
    var slKey by remember { mutableStateOf("") }
    var aaKey by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }

    AlertDialog(onDismissRequest = onDismiss,
        title = { Text("Configure Alias Provider") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Aliases forward all emails to your real inbox. " +
                        "Configure one provider (SimpleLogin is free and open-source).",
                    style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(value = email, onValueChange = { email = it },
                    label = { Text("Your real email to protect") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                HorizontalDivider()
                Text("SimpleLogin (simplelogin.io)", fontWeight = FontWeight.Medium, fontSize = 13.sp)
                OutlinedTextField(value = slKey, onValueChange = { slKey = it },
                    label = { Text("SimpleLogin API key (free)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                Text("— OR —", color = MaterialTheme.colorScheme.onSurfaceVariant,
                    fontSize = 12.sp, modifier = Modifier.align(Alignment.CenterHorizontally))
                Text("AnonAddy (app.addy.io)", fontWeight = FontWeight.Medium, fontSize = 13.sp)
                OutlinedTextField(value = aaKey, onValueChange = { aaKey = it },
                    label = { Text("AnonAddy API key (free tier available)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                Text("Without a key: uses disposable mail.tm addresses (no email forwarding)",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        },
        confirmButton = {
            Button(onClick = { onSave(slKey, aaKey, email) }) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}
