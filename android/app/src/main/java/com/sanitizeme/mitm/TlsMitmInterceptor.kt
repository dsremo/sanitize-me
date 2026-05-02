package com.sanitizeme.mitm

import android.util.Log
import com.sanitizeme.monitor.TrafficLogger
import com.sanitizeme.sanitizer.SanitizationEngine
import java.io.*
import java.net.Socket
import java.security.KeyStore
import javax.net.ssl.*

/**
 * TLS Man-in-the-Middle interceptor.
 *
 * When activated:
 *  1. Presents a dynamically-signed fake certificate to the client app
 *  2. Opens a real TLS connection to the actual server
 *  3. Decrypts and reads the plaintext HTTP request
 *  4. Passes it through SanitizationEngine
 *  5. Re-encrypts and forwards the sanitized request to the server
 *  6. Pipes the response back to the app
 *
 * Requires: local CA cert installed as trusted on the device.
 * Without it, the client app's TLS handshake will fail → fallback to transparent tunnel.
 */
class TlsMitmInterceptor private constructor() {

    companion object {
        private const val TAG = "TlsMitm"

        @Volatile private var _instance: TlsMitmInterceptor? = null
        fun getInstance() = _instance ?: synchronized(this) {
            _instance ?: TlsMitmInterceptor().also { _instance = it }
        }

        fun init(ca: CertificateAuthority) {
            getInstance().certificateAuthority = ca
            getInstance().isEnabled = true
            Log.i(TAG, "TLS MitM initialized with local CA")
        }
    }

    var isEnabled = false
    private lateinit var certificateAuthority: CertificateAuthority

    // Hosts for which we have successfully performed MitM (build trust list dynamically)
    private val interceptedHosts = mutableSetOf<String>()

    fun hasCertFor(host: String): Boolean = isEnabled

    /**
     * Performs full TLS MitM interception between clientSocket and serverSocket.
     *
     * @param host         The target hostname (for SNI + leaf cert generation)
     * @param clientSocket Raw socket from the device app (already past CONNECT handshake)
     * @param serverSocket Raw socket to the real server (already TCP-connected)
     */
    fun intercept(
        host: String,
        clientSocket: Socket,
        serverSocket: Socket,
        sanitizationEngine: SanitizationEngine,
        trafficLogger: TrafficLogger
    ) {
        try {
            // ── Step 1: TLS handshake with the app (we impersonate the real server) ──
            val (leafCert, leafKey) = certificateAuthority.getCertForHost(host)

            val keyStore = KeyStore.getInstance("PKCS12").apply {
                load(null, null)
                setKeyEntry("key", leafKey, null, arrayOf(leafCert))
            }
            val kmf = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm()).apply {
                init(keyStore, null)
            }
            val clientSslContext = SSLContext.getInstance("TLS").apply {
                init(kmf.keyManagers, null, null)
            }
            val clientSslSocket = clientSslContext.socketFactory.createSocket(
                clientSocket, clientSocket.inetAddress.hostAddress, clientSocket.port, true
            ) as SSLSocket
            clientSslSocket.useClientMode = false
            clientSslSocket.startHandshake()
            Log.d(TAG, "Client-side TLS handshake OK for $host")

            // ── Step 2: TLS handshake with the real server ──────────────────────────
            val serverSslContext = SSLContext.getInstance("TLS")
            serverSslContext.init(null, null, null)   // Use system trust anchors
            val serverSslSocket = serverSslContext.socketFactory.createSocket(
                serverSocket, host, 443, true
            ) as SSLSocket
            serverSslSocket.useClientMode = true
            serverSslSocket.startHandshake()
            Log.d(TAG, "Server-side TLS handshake OK for $host")

            interceptedHosts.add(host)

            // ── Step 3: Read, sanitize, forward ─────────────────────────────────────
            val clientIn  = BufferedReader(InputStreamReader(clientSslSocket.inputStream))
            val clientOut = clientSslSocket.outputStream
            val serverIn  = BufferedReader(InputStreamReader(serverSslSocket.inputStream))
            val serverOut = serverSslSocket.outputStream

            // Read request line
            val requestLine = clientIn.readLine() ?: return
            val headers = mutableMapOf<String, String>()
            var line: String?
            while (clientIn.readLine().also { line = it } != null && line!!.isNotEmpty()) {
                val idx = line!!.indexOf(':')
                if (idx > 0) headers[line!!.substring(0, idx).trim()] = line!!.substring(idx + 1).trim()
            }

            // Sanitize headers
            val cleanHeaders = sanitizationEngine.sanitizeHeaders(headers)

            // Read body if present
            val contentLength = headers["Content-Length"]?.toIntOrNull() ?: 0
            val rawBody = if (contentLength > 0) {
                val buf = CharArray(contentLength)
                clientIn.read(buf)
                String(buf)
            } else ""

            val cleanBody = if (rawBody.isNotBlank()) {
                val sanitized = sanitizationEngine.sanitizeJsonBody(rawBody)
                trafficLogger.logSanitized("https://$host", rawBody, sanitized)
                sanitized
            } else ""

            // Forward sanitized request to real server
            serverOut.write("$requestLine\r\n".toByteArray())
            cleanHeaders.forEach { (k, v) -> serverOut.write("$k: $v\r\n".toByteArray()) }
            if (cleanBody.isNotBlank()) {
                serverOut.write("Content-Length: ${cleanBody.length}\r\n".toByteArray())
            }
            serverOut.write("\r\n".toByteArray())
            if (cleanBody.isNotBlank()) serverOut.write(cleanBody.toByteArray())
            serverOut.flush()

            // Pipe response back to client unchanged
            pipe(serverSslSocket.inputStream, clientSslSocket.outputStream)

        } catch (e: Exception) {
            Log.e(TAG, "MitM interception failed for $host: ${e.message}")
            // Fall through — sockets will be closed by caller
        }
    }

    private fun pipe(input: InputStream, output: OutputStream) {
        try {
            val buf = ByteArray(8192)
            var n: Int
            while (input.read(buf).also { n = it } != -1) {
                output.write(buf, 0, n)
                output.flush()
            }
        } catch (_: Exception) {}
    }
}
