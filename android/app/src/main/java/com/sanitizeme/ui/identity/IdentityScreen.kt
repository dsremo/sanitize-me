package com.sanitizeme.ui.identity

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.sanitizeme.identity.VaultEntry

@Composable
fun IdentityScreen(vm: IdentityViewModel = viewModel()) {
    val entries by vm.entries.collectAsStateWithLifecycle()
    val tempEmail by vm.currentTempEmail.collectAsStateWithLifecycle()
    val generatedPassword by vm.generatedPassword.collectAsStateWithLifecycle()
    var showAddDialog by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Identity Vault", fontWeight = FontWeight.Bold, fontSize = 20.sp,
                modifier = Modifier.weight(1f))
            IconButton(onClick = { showAddDialog = true }) {
                Icon(Icons.Default.Add, "Add credential")
            }
        }

        Spacer(Modifier.height(12.dp))

        // ── Temp Email Card ──────────────────────────────────────────────────
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Email, null, tint = MaterialTheme.colorScheme.primary)
                    Spacer(Modifier.width(8.dp))
                    Text("Temporary Email", fontWeight = FontWeight.SemiBold)
                }
                Spacer(Modifier.height(8.dp))

                if (tempEmail != null) {
                    SelectionContainer {
                        Text(tempEmail!!, fontWeight = FontWeight.Medium, fontSize = 14.sp,
                            color = MaterialTheme.colorScheme.primary)
                    }
                    Spacer(Modifier.height(4.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { vm.checkInbox() }, modifier = Modifier.weight(1f)) {
                            Text("Check Inbox", fontSize = 12.sp)
                        }
                        OutlinedButton(onClick = { vm.destroyInbox() }, modifier = Modifier.weight(1f)) {
                            Text("Destroy", fontSize = 12.sp, color = MaterialTheme.colorScheme.error)
                        }
                    }
                } else {
                    Button(onClick = { vm.generateTempEmail() }, modifier = Modifier.fillMaxWidth()) {
                        Icon(Icons.Default.Add, null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text("Generate Temp Email")
                    }
                }
            }
        }

        Spacer(Modifier.height(8.dp))

        // ── Password Generator ───────────────────────────────────────────────
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Key, null, tint = MaterialTheme.colorScheme.primary)
                    Spacer(Modifier.width(8.dp))
                    Text("Password Generator", fontWeight = FontWeight.SemiBold)
                }
                Spacer(Modifier.height(8.dp))
                if (generatedPassword != null) {
                    SelectionContainer {
                        Text(generatedPassword!!, fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace,
                            fontSize = 13.sp, color = Color(0xFF1B5E20))
                    }
                    Spacer(Modifier.height(4.dp))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.generatePassword() }, modifier = Modifier.weight(1f)) {
                        Text(if (generatedPassword == null) "Generate" else "Regenerate", fontSize = 12.sp)
                    }
                    if (generatedPassword != null) {
                        OutlinedButton(onClick = { vm.copyPassword() }, modifier = Modifier.weight(1f)) {
                            Text("Copy", fontSize = 12.sp)
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(12.dp))

        // ── Stored Credentials ───────────────────────────────────────────────
        Text("Stored Credentials", fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(8.dp))

        if (entries.isEmpty()) {
            Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
                Text("No credentials stored yet", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(entries, key = { it.id }) { entry ->
                    VaultEntryCard(entry, onDelete = { vm.deleteEntry(entry) })
                }
            }
        }
    }

    if (showAddDialog) {
        AddCredentialDialog(
            onDismiss = { showAddDialog = false },
            onSave = { label, service, email, password ->
                vm.storeCredential(label, service, email, password)
                showAddDialog = false
            }
        )
    }
}

@Composable
private fun VaultEntryCard(entry: VaultEntry, onDelete: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Default.Lock, null, tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(24.dp))
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(entry.label, fontWeight = FontWeight.Medium)
                Text(entry.service, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (entry.breachDetected) {
                    Text("BREACH DETECTED — rotate immediately",
                        fontSize = 11.sp, color = MaterialTheme.colorScheme.error,
                        fontWeight = FontWeight.Bold)
                }
                if (System.currentTimeMillis() > entry.rotateAfter) {
                    Text("Rotation due", fontSize = 11.sp, color = Color(0xFFF57F17))
                }
            }
            IconButton(onClick = onDelete) {
                Icon(Icons.Default.Delete, "Delete", tint = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@Composable
private fun AddCredentialDialog(onDismiss: () -> Unit, onSave: (String, String, String, String) -> Unit) {
    var label by remember { mutableStateOf("") }
    var service by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Add Credential") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(value = label, onValueChange = { label = it },
                    label = { Text("Label (e.g. Google - temp)") }, singleLine = true)
                OutlinedTextField(value = service, onValueChange = { service = it },
                    label = { Text("Service (e.g. google.com)") }, singleLine = true)
                OutlinedTextField(value = email, onValueChange = { email = it },
                    label = { Text("Email") }, singleLine = true)
                OutlinedTextField(value = password, onValueChange = { password = it },
                    label = { Text("Password") }, singleLine = true)
            }
        },
        confirmButton = {
            TextButton(onClick = { if (label.isNotBlank()) onSave(label, service, email, password) }) {
                Text("Save")
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun SelectionContainer(content: @Composable () -> Unit) {
    androidx.compose.foundation.text.selection.SelectionContainer { content() }
}
