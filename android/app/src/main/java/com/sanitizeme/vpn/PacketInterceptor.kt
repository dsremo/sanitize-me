package com.sanitizeme.vpn

import android.os.ParcelFileDescriptor
import android.util.Log
import com.sanitizeme.monitor.TrafficLogger
import kotlinx.coroutines.isActive
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.*
import java.nio.ByteBuffer
import kotlin.coroutines.coroutineContext

/**
 * Reads raw IP packets from the tun interface.
 * Rewrites destination for HTTP/HTTPS traffic to the local proxy.
 * Everything else is forwarded directly (protected from VPN loop).
 */
class PacketInterceptor(
    private val vpnInterface: ParcelFileDescriptor,
    private val proxyPort: Int,
    private val protect: (Int) -> Boolean,
    private val trafficLogger: TrafficLogger
) {
    companion object {
        private const val TAG = "PacketInterceptor"
        private const val MAX_PACKET_SIZE = 65536
        private const val IP_PROTO_TCP = 6
        private const val IP_PROTO_UDP = 17
        private const val PORT_HTTP = 80
        private const val PORT_HTTPS = 443
    }

    private val inputStream = FileInputStream(vpnInterface.fileDescriptor)
    private val outputStream = FileOutputStream(vpnInterface.fileDescriptor)
    private val buffer = ByteBuffer.allocate(MAX_PACKET_SIZE)

    /**
     * Main packet processing loop — runs on IO dispatcher.
     * Reads packets from tun, identifies TCP/80 and TCP/443,
     * rewrites destination to local proxy, writes back to tun.
     */
    suspend fun startProcessing() {
        Log.i(TAG, "Packet interceptor started")
        val rawBuffer = ByteArray(MAX_PACKET_SIZE)

        while (coroutineContext.isActive) {
            try {
                val bytesRead = inputStream.read(rawBuffer)
                if (bytesRead <= 0) continue

                buffer.clear()
                buffer.put(rawBuffer, 0, bytesRead)
                buffer.flip()

                processPacket(rawBuffer, bytesRead)
            } catch (e: Exception) {
                if (coroutineContext.isActive) {
                    Log.e(TAG, "Packet read error: ${e.message}")
                }
            }
        }
        Log.i(TAG, "Packet interceptor stopped")
    }

    private fun processPacket(packet: ByteArray, length: Int) {
        if (length < 20) return // Too small for IP header

        val version = (packet[0].toInt() shr 4) and 0xF
        if (version != 4) return // IPv6 not handled yet

        val protocol = packet[9].toInt() and 0xFF
        if (protocol != IP_PROTO_TCP) {
            // Non-TCP: forward as-is (UDP, ICMP, etc.)
            forwardRaw(packet, length)
            return
        }

        // IP header length
        val ihl = (packet[0].toInt() and 0xF) * 4
        if (length < ihl + 20) return // Too small for TCP header

        val destPort = ((packet[ihl + 2].toInt() and 0xFF) shl 8) or (packet[ihl + 3].toInt() and 0xFF)

        when (destPort) {
            PORT_HTTP, PORT_HTTPS -> {
                // Extract original destination for Host header preservation
                val destIp = "${packet[16].toInt() and 0xFF}.${packet[17].toInt() and 0xFF}" +
                        ".${packet[18].toInt() and 0xFF}.${packet[19].toInt() and 0xFF}"
                val srcPort = ((packet[ihl].toInt() and 0xFF) shl 8) or (packet[ihl + 1].toInt() and 0xFF)

                trafficLogger.logIntercepted(destIp, destPort, srcPort)

                // Rewrite destination to local proxy (127.0.0.1:proxyPort)
                val redirected = rewriteDestination(packet, length, ihl, proxyPort)
                outputStream.write(redirected, 0, length)
            }
            else -> forwardRaw(packet, length)
        }
    }

    /**
     * Rewrites destination IP to 127.0.0.1 and destination port to proxyPort.
     * Recalculates IP and TCP checksums.
     */
    private fun rewriteDestination(packet: ByteArray, length: Int, ihl: Int, newPort: Int): ByteArray {
        val modified = packet.copyOf(length)

        // Rewrite destination IP to 127.0.0.1
        modified[16] = 127
        modified[17] = 0
        modified[18] = 0
        modified[19] = 1

        // Rewrite destination port
        modified[ihl + 2] = ((newPort shr 8) and 0xFF).toByte()
        modified[ihl + 3] = (newPort and 0xFF).toByte()

        // Recalculate IP checksum
        modified[10] = 0
        modified[11] = 0
        val ipChecksum = calculateChecksum(modified, 0, ihl)
        modified[10] = ((ipChecksum shr 8) and 0xFF).toByte()
        modified[11] = (ipChecksum and 0xFF).toByte()

        // Recalculate TCP checksum
        val tcpLength = length - ihl
        modified[ihl + 16] = 0
        modified[ihl + 17] = 0
        val tcpChecksum = calculateTcpChecksum(modified, ihl, tcpLength)
        modified[ihl + 16] = ((tcpChecksum shr 8) and 0xFF).toByte()
        modified[ihl + 17] = (tcpChecksum and 0xFF).toByte()

        return modified
    }

    private fun forwardRaw(packet: ByteArray, length: Int) {
        outputStream.write(packet, 0, length)
    }

    private fun calculateChecksum(data: ByteArray, offset: Int, length: Int): Int {
        var sum = 0
        var i = offset
        while (i < offset + length - 1) {
            sum += ((data[i].toInt() and 0xFF) shl 8) or (data[i + 1].toInt() and 0xFF)
            i += 2
        }
        if (length % 2 != 0) {
            sum += (data[offset + length - 1].toInt() and 0xFF) shl 8
        }
        while (sum shr 16 != 0) sum = (sum and 0xFFFF) + (sum shr 16)
        return sum.inv() and 0xFFFF
    }

    private fun calculateTcpChecksum(packet: ByteArray, ihl: Int, tcpLength: Int): Int {
        // Pseudo-header: src IP, dst IP, zero, protocol (6), TCP length
        val pseudo = ByteArray(12 + tcpLength)
        System.arraycopy(packet, 12, pseudo, 0, 4) // src IP
        System.arraycopy(packet, 16, pseudo, 4, 4) // dst IP
        pseudo[8] = 0
        pseudo[9] = 6 // TCP
        pseudo[10] = ((tcpLength shr 8) and 0xFF).toByte()
        pseudo[11] = (tcpLength and 0xFF).toByte()
        System.arraycopy(packet, ihl, pseudo, 12, tcpLength)
        return calculateChecksum(pseudo, 0, pseudo.size)
    }
}
