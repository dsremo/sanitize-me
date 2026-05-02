package com.sanitizeme.ui

import android.content.Intent
import android.net.VpnService
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.navigation.NavDestination.Companion.hierarchy
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.sanitizeme.ui.dashboard.DashboardScreen
import com.sanitizeme.ui.identity.IdentityScreen
import com.sanitizeme.ui.mapper.IdentityMapperScreen
import com.sanitizeme.ui.settings.SettingsScreen
import com.sanitizeme.ui.theme.SanitizeMeTheme
import com.sanitizeme.ui.traffic.TrafficScreen
import com.sanitizeme.vpn.SanitizeVpnService

class MainActivity : ComponentActivity() {

    private val vpnPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == RESULT_OK) startVpn()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            SanitizeMeTheme {
                SanitizeMeApp(
                    onStartVpn = { requestVpnPermission() },
                    onStopVpn  = { stopVpn() }
                )
            }
        }
    }

    private fun requestVpnPermission() {
        val intent = VpnService.prepare(this)
        if (intent != null) {
            vpnPermissionLauncher.launch(intent)
        } else {
            startVpn()
        }
    }

    private fun startVpn() {
        startForegroundService(
            Intent(this, SanitizeVpnService::class.java).apply {
                action = SanitizeVpnService.ACTION_START
            }
        )
    }

    private fun stopVpn() {
        startService(
            Intent(this, SanitizeVpnService::class.java).apply {
                action = SanitizeVpnService.ACTION_STOP
            }
        )
    }
}

// ── Navigation ───────────────────────────────────────────────────────────────

sealed class Screen(val route: String, val label: String, val icon: androidx.compose.ui.graphics.vector.ImageVector) {
    object Dashboard : Screen("dashboard", "Shield",   Icons.Default.Security)
    object Traffic   : Screen("traffic",   "Traffic",  Icons.Default.NetworkCheck)
    object Identity  : Screen("identity",  "Identity", Icons.Default.Person)
    object Mapper    : Screen("mapper",    "Aliases",  Icons.Default.AlternateEmail)
    object Settings  : Screen("settings",  "Settings", Icons.Default.Settings)
}

@Composable
fun SanitizeMeApp(onStartVpn: () -> Unit, onStopVpn: () -> Unit) {
    val navController = rememberNavController()

    val items = listOf(Screen.Dashboard, Screen.Traffic, Screen.Identity, Screen.Mapper, Screen.Settings)

    Scaffold(
        bottomBar = {
            NavigationBar {
                val navBackStackEntry by navController.currentBackStackEntryAsState()
                val currentDestination = navBackStackEntry?.destination

                items.forEach { screen ->
                    NavigationBarItem(
                        icon = { Icon(screen.icon, contentDescription = screen.label) },
                        label = { Text(screen.label) },
                        selected = currentDestination?.hierarchy?.any { it.route == screen.route } == true,
                        onClick = {
                            navController.navigate(screen.route) {
                                popUpTo(navController.graph.findStartDestination().id) { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        }
                    )
                }
            }
        }
    ) { innerPadding ->
        NavHost(
            navController = navController,
            startDestination = Screen.Dashboard.route,
            modifier = Modifier.padding(innerPadding)
        ) {
            composable(Screen.Dashboard.route) {
                DashboardScreen(onStartVpn = onStartVpn, onStopVpn = onStopVpn)
            }
            composable(Screen.Traffic.route) { TrafficScreen() }
            composable(Screen.Identity.route) { IdentityScreen() }
            composable(Screen.Mapper.route)   { IdentityMapperScreen() }
            composable(Screen.Settings.route) { SettingsScreen() }
        }
    }
}
