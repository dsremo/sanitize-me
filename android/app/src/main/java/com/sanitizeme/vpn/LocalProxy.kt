package com.sanitizeme.vpn

import android.util.Log
import com.sanitizeme.monitor.TrafficLogger
import com.sanitizeme.sanitizer.SanitizationEngine
import kotlinx.coroutines.*
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.*
import java.net.*
import java.util.concurrent.TimeUnit

/**
 * Local HTTP/HTTPS proxy running on 127.0.0.1:proxyPort.
 * Receives redirected traffic from PacketInterceptor,
 * applies SanitizationEngine, then forwards to real internet.
 *
 * For HTTPS: acts as CONNECT-based tunnel with optional MitM (when CA is installed).
 */
class LocalProxy(
    private val port: Int,
    private val sanitizationEngine: SanitizationEngine,
    private val trafficLogger: TrafficLogger,
    private val protect: (Int) -> Boolean
) {
    companion object {
        private const val TAG = "LocalProxy"
        private const val CONNECT_TIMEOUT = 15L
        private const val READ_TIMEOUT = 30L
    }

    private var serverSocket: ServerSocket? = null
    private val proxyScope = CoroutineScope(Dispatchers.IO + SupervisorJob())

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(CONNECT_TIMEOUT, TimeUnit.SECONDS)
        .readTimeout(READ_TIMEOUT, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    suspend fun start() {
        serverSocket = ServerSocket(port, 50, InetAddress.getLoopbackAddress())
        Log.i(TAG, "Local proxy listening on 127.0.0.1:$port")

        while (proxyScope.isActive) {
            try {
                val client = serverSocket!!.accept()
                proxyScope.launch { handleClient(client) }
            } catch (e: Exception) {
                if (proxyScope.isActive) Log.e(TAG, "Accept error: ${e.message}")
            }
        }
    }

    fun stop() {
        proxyScope.cancel()
        serverSocket?.close()
    }

    private suspend fun handleClient(clientSocket: Socket) = withContext(Dispatchers.IO) {
        try {
            val input = BufferedReader(InputStreamReader(clientSocket.getInputStream()))
            val output = clientSocket.getOutputStream()

            val requestLine = input.readLine() ?: return@withContext
            Log.d(TAG, "Proxy request: $requestLine")

            val parts = requestLine.trim().split(" ")
            if (parts.size < 3) return@withContext

            val method = parts[0]
            val url = parts[1]

            // Parse headers
            val headers = mutableMapOf<String, String>()
            var line: String?
            while (input.readLine().also { line = it } != null && line!!.isNotEmpty()) {
                val colonIdx = line!!.indexOf(':')
                if (colonIdx > 0) {
                    val key = line!!.substring(0, colonIdx).trim()
                    val value = line!!.substring(colonIdx + 1).trim()
                    headers[key] = value
                }
            }

            when (method) {
                "CONNECT" -> handleHttpsConnect(url, clientSocket, output)
                else -> handleHttp(method, url, headers, input, output)
            }
        } catch (e: Exception) {
            Log.e(TAG, "Client handler error: ${e.message}")
        } finally {
            clientSocket.close()
        }
    }

    /**
     * HTTP: full inspection and sanitization possible.
     */
    private suspend fun handleHttp(
        method: String,
        url: String,
        headers: Map<String, String>,
        body: BufferedReader,
        output: OutputStream
    ) {
        try {
            // Build sanitized request
            val sanitizedHeaders = sanitizationEngine.sanitizeHeaders(headers)
            val contentLength = headers["Content-Length"]?.toIntOrNull() ?: 0

            val requestBuilder = Request.Builder().url(url)
            sanitizedHeaders.forEach { (k, v) -> requestBuilder.header(k, v) }

            val requestBody = if (contentLength > 0) {
                val bodyChars = CharArray(contentLength)
                body.read(bodyChars)
                val rawBody = String(bodyChars)
                // Tell sanitization engine which host this request is going to
                // so IdentityMapper can substitute the correct alias email
                try { sanitizationEngine.currentDestinationHost = java.net.URL(url).host } catch (_: Exception) {}
                val sanitizedBody = sanitizationEngine.sanitizeJsonBody(rawBody)
                trafficLogger.logSanitized(url, rawBody, sanitizedBody)
                sanitizedBody.toRequestBody(
                    headers["Content-Type"]?.toMediaTypeOrNull()
                )
            } else null

            val request = requestBuilder
                .method(method, requestBody)
                .build()

            val response = httpClient.newCall(request).execute()

            // Write response back to client
            val statusLine = "HTTP/1.1 ${response.code} ${response.message}\r\n"
            output.write(statusLine.toByteArray())
            response.headers.forEach { (k, v) -> output.write("$k: $v\r\n".toByteArray()) }
            output.write("\r\n".toByteArray())
            response.body?.bytes()?.let { output.write(it) }
            output.flush()

        } catch (e: Exception) {
            Log.e(TAG, "HTTP handler error: ${e.message}")
            output.write("HTTP/1.1 502 Bad Gateway\r\n\r\n".toByteArray())
        }
    }

    /**
     * HTTPS CONNECT tunnel.
     * If MitM CA is installed → full TLS interception + sanitization.
     * Otherwise → transparent tunnel (traffic passes through unmodified).
     */
    private fun handleHttpsConnect(target: String, clientSocket: Socket, output: OutputStream) {
        val (host, port) = parseHostPort(target)

        try {
            // Connect to real server
            val serverSocket = Socket()
            protect(serverSocket.fd().descriptor)
            serverSocket.connect(InetSocketAddress(host, port), 15000)

            // Tell client the tunnel is ready
            output.write("HTTP/1.1 200 Connection Established\r\n\r\n".toByteArray())
            output.flush()

            // Check if we have a MitM CA installed for this host
            val mitmInterceptor = TlsMitmInterceptor.getInstance()
            if (mitmInterceptor.isEnabled && mitmInterceptor.hasCertFor(host)) {
                mitmInterceptor.intercept(
                    host = host,
                    clientSocket = clientSocket,
                    serverSocket = serverSocket,
                    sanitizationEngine = sanitizationEngine,
                    trafficLogger = trafficLogger
                )
            } else {
                // Transparent tunnel — pipe bytes both ways
                pipeSockets(clientSocket, serverSocket)
            }
        } catch (e: Exception) {
            Log.e(TAG, "HTTPS CONNECT error for $target: ${e.message}")
        }
    }

    private fun pipeSockets(s1: Socket, s2: Socket) {
        val t1 = Thread { pipe(s1.getInputStream(), s2.getOutputStream()) }
        val t2 = Thread { pipe(s2.getInputStream(), s1.getOutputStream()) }
        t1.start(); t2.start()
        t1.join(); t2.join()
        s1.close(); s2.close()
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

    private fun parseHostPort(hostPort: String): Pair<String, Int> {
        val lastColon = hostPort.lastIndexOf(':')
        return if (lastColon > 0) {
            Pair(hostPort.substring(0, lastColon), hostPort.substring(lastColon + 1).toIntOrNull() ?: 443)
        } else {
            Pair(hostPort, 443)
        }
    }

    private fun Socket.fd(): java.io.FileDescriptor {
        val field = Socket::class.java.getDeclaredField("impl")
        field.isAccessible = true
        val impl = field.get(this)
        val fdField = impl.javaClass.getDeclaredField("fd")
        fdField.isAccessible = true
        return fdField.get(impl) as java.io.FileDescriptor
    }
}
