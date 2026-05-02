package com.sanitizeme.vpn

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.VpnService
import android.os.ParcelFileDescriptor
import android.util.Log
import androidx.core.app.NotificationCompat
import com.sanitizeme.R
import com.sanitizeme.monitor.TrafficLogger
import com.sanitizeme.sanitizer.BlocklistManager
import com.sanitizeme.sanitizer.SanitizationEngine
import com.sanitizeme.ui.MainActivity
import kotlinx.coroutines.*
import java.io.FileInputStream
import java.io.FileOutputStream
import java.nio.ByteBuffer

/**
 * Core VPN service — creates a local tun interface, routes ALL device traffic
 * through it, then applies sanitization before forwarding to the internet.
 *
 * Architecture:
 *   App traffic → tun0 (virtual interface)
 *               → PacketInterceptor (parse raw IP packets)
 *               → LocalProxy (HTTP/HTTPS via OkHttp)
 *               → SanitizationEngine (strip/mask PII)
 *               → Real internet
 */
class SanitizeVpnService : VpnService() {

    companion object {
        private const val TAG = "SanitizeVPN"
        const val ACTION_START = "com.sanitizeme.vpn.START"
        const val ACTION_STOP = "com.sanitizeme.vpn.STOP"
        const val NOTIFICATION_ID = 1001
        const val CHANNEL_ID = "sanitize_vpn_channel"
        const val LOCAL_PROXY_PORT = 8899
        const val VPN_ADDRESS = "10.0.0.2"
        const val VPN_ROUTE = "0.0.0.0"
        const val VPN_DNS = "1.1.1.1" // Cloudflare — replace with local DNS if preferred
    }

    private var vpnInterface: ParcelFileDescriptor? = null
    private var vpnScope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private var isRunning = false

    private lateinit var packetInterceptor: PacketInterceptor
    private lateinit var localProxy: LocalProxy
    private lateinit var sanitizationEngine: SanitizationEngine
    private lateinit var trafficLogger: TrafficLogger
    private lateinit var blocklistManager: BlocklistManager

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> startVpn()
            ACTION_STOP -> stopVpn()
        }
        return START_STICKY
    }

    private fun startVpn() {
        if (isRunning) return
        Log.i(TAG, "Starting SanitizeMe VPN")

        startForeground(NOTIFICATION_ID, buildNotification("Active — sanitizing traffic"))

        // Initialize subsystems
        blocklistManager = BlocklistManager(applicationContext)
        sanitizationEngine = SanitizationEngine(applicationContext, blocklistManager)
        trafficLogger = TrafficLogger(applicationContext)

        // Start local HTTPS proxy on loopback — all intercepted traffic goes here
        localProxy = LocalProxy(
            port = LOCAL_PROXY_PORT,
            sanitizationEngine = sanitizationEngine,
            trafficLogger = trafficLogger,
            protect = { socket -> protect(socket) }
        )

        vpnScope.launch { localProxy.start() }

        // Build the VPN interface
        vpnInterface = Builder()
            .setSession("SanitizeMe")
            .addAddress(VPN_ADDRESS, 32)
            .addRoute(VPN_ROUTE, 0)          // Capture ALL traffic
            .addDnsServer(VPN_DNS)
            .setMtu(1500)
            .establish()

        if (vpnInterface == null) {
            Log.e(TAG, "Failed to establish VPN interface")
            stopSelf()
            return
        }

        isRunning = true

        // Start packet processing loop
        packetInterceptor = PacketInterceptor(
            vpnInterface = vpnInterface!!,
            proxyPort = LOCAL_PROXY_PORT,
            protect = { socket -> protect(socket) },
            trafficLogger = trafficLogger
        )

        vpnScope.launch { packetInterceptor.startProcessing() }

        Log.i(TAG, "VPN tunnel established — all traffic routed through sanitizer")
    }

    private fun stopVpn() {
        Log.i(TAG, "Stopping SanitizeMe VPN")
        isRunning = false
        vpnScope.cancel()
        vpnScope = CoroutineScope(Dispatchers.IO + SupervisorJob())
        localProxy.stop()
        vpnInterface?.close()
        vpnInterface = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        stopVpn()
        super.onDestroy()
    }

    private fun buildNotification(status: String): Notification {
        val channel = NotificationChannel(
            CHANNEL_ID,
            "SanitizeMe VPN",
            NotificationManager.IMPORTANCE_LOW
        ).apply { description = "Privacy VPN active" }

        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(channel)

        val openIntent = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE
        )

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_shield)
            .setContentTitle("SanitizeMe")
            .setContentText(status)
            .setContentIntent(openIntent)
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }
}
