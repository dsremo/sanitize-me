package com.sanitizeme.mitm

import android.content.Context
import android.util.Log
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.*
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import java.io.File
import java.math.BigInteger
import java.security.*
import java.security.cert.X509Certificate
import java.util.*

/**
 * Generates and manages a local Certificate Authority (CA) used for TLS MitM.
 *
 * On first run: generates a 2048-bit RSA CA key pair + self-signed cert,
 * persists both to encrypted storage.
 *
 * Usage: the CA cert must be installed as a trusted user certificate on the
 * device (Settings → Security → Install Certificate), OR injected via
 * Conscrypt namespace mount on rooted devices.
 *
 * For each intercepted HTTPS host, a leaf certificate is dynamically signed
 * by this CA — indistinguishable from a real cert to the app.
 */
class CertificateAuthority(private val context: Context) {

    companion object {
        private const val TAG = "CertificateAuthority"
        private const val CA_KEY_FILE = "sanitizeme_ca.key"
        private const val CA_CERT_FILE = "sanitizeme_ca.crt"
        private const val KEY_ALGORITHM = "RSA"
        private const val KEY_SIZE = 2048
        private const val SIGNATURE_ALGORITHM = "SHA256WithRSAEncryption"
        private const val CA_VALIDITY_DAYS = 3650  // 10 years
        private const val LEAF_VALIDITY_DAYS = 365
    }

    lateinit var caCert: X509Certificate
        private set
    lateinit var caPrivateKey: PrivateKey
        private set

    // Cache of dynamically generated leaf certs per hostname
    private val leafCertCache = mutableMapOf<String, Pair<X509Certificate, PrivateKey>>()

    init {
        loadOrGenerate()
    }

    private fun loadOrGenerate() {
        val keyFile = File(context.filesDir, CA_KEY_FILE)
        val certFile = File(context.filesDir, CA_CERT_FILE)

        if (keyFile.exists() && certFile.exists()) {
            try {
                loadFromDisk(keyFile, certFile)
                Log.i(TAG, "Loaded existing CA: ${caCert.subjectDN}")
                return
            } catch (e: Exception) {
                Log.w(TAG, "Failed to load CA from disk, regenerating: ${e.message}")
            }
        }
        generateNewCA(keyFile, certFile)
    }

    private fun generateNewCA(keyFile: File, certFile: File) {
        Log.i(TAG, "Generating new local CA key pair...")
        val keyGen = KeyPairGenerator.getInstance(KEY_ALGORITHM)
        keyGen.initialize(KEY_SIZE, SecureRandom())
        val keyPair = keyGen.generateKeyPair()

        val subject = X500Name("CN=SanitizeMe Local CA, O=SanitizeMe, C=US")
        val serial = BigInteger.valueOf(System.currentTimeMillis())
        val notBefore = Date()
        val notAfter = Date(notBefore.time + CA_VALIDITY_DAYS * 86400_000L)

        val builder = JcaX509v3CertificateBuilder(
            subject, serial, notBefore, notAfter, subject, keyPair.public
        ).apply {
            addExtension(Extension.basicConstraints, true, BasicConstraints(true))
            addExtension(Extension.keyUsage, true,
                KeyUsage(KeyUsage.keyCertSign or KeyUsage.cRLSign or KeyUsage.digitalSignature))
            addExtension(Extension.subjectKeyIdentifier, false,
                SubjectKeyIdentifier(keyPair.public.encoded))
        }

        val signer = JcaContentSignerBuilder(SIGNATURE_ALGORITHM).build(keyPair.private)
        caCert = JcaX509CertificateConverter().getCertificate(builder.build(signer))
        caPrivateKey = keyPair.private

        // Persist to app-private storage
        keyFile.writeBytes(keyPair.private.encoded)
        certFile.writeBytes(caCert.encoded)

        Log.i(TAG, "CA generated. Serial: $serial")
        Log.i(TAG, "Install this CA on your device to enable HTTPS interception:")
        Log.i(TAG, "  adb pull ${certFile.absolutePath}")
    }

    private fun loadFromDisk(keyFile: File, certFile: File) {
        val keyBytes = keyFile.readBytes()
        val certBytes = certFile.readBytes()

        val keyFactory = KeyFactory.getInstance(KEY_ALGORITHM)
        caPrivateKey = keyFactory.generatePrivate(java.security.spec.PKCS8EncodedKeySpec(keyBytes))

        val certFactory = java.security.cert.CertificateFactory.getInstance("X.509")
        caCert = certFactory.generateCertificate(certBytes.inputStream()) as X509Certificate
    }

    /**
     * Dynamically generates a leaf certificate for the given hostname,
     * signed by our local CA. Caches the result for reuse.
     */
    fun getCertForHost(hostname: String): Pair<X509Certificate, PrivateKey> {
        leafCertCache[hostname]?.let { return it }

        val keyGen = KeyPairGenerator.getInstance(KEY_ALGORITHM)
        keyGen.initialize(2048, SecureRandom())
        val leafKeyPair = keyGen.generateKeyPair()

        val subject = X500Name("CN=$hostname, O=SanitizeMe-Intercept, C=US")
        val serial = BigInteger.valueOf(System.currentTimeMillis() + hostname.hashCode())
        val notBefore = Date()
        val notAfter = Date(notBefore.time + LEAF_VALIDITY_DAYS * 86400_000L)

        val builder = JcaX509v3CertificateBuilder(
            X500Name("CN=SanitizeMe Local CA, O=SanitizeMe, C=US"),
            serial, notBefore, notAfter, subject, leafKeyPair.public
        ).apply {
            addExtension(Extension.basicConstraints, false, BasicConstraints(false))
            addExtension(Extension.keyUsage, true,
                KeyUsage(KeyUsage.digitalSignature or KeyUsage.keyEncipherment))
            addExtension(Extension.extendedKeyUsage, false,
                ExtendedKeyUsage(arrayOf(KeyPurposeId.id_kp_serverAuth)))
            // SAN: Subject Alternative Name
            val sanBuilder = GeneralNamesBuilder()
            sanBuilder.addName(GeneralName(GeneralName.dNSName, hostname))
            if (hostname.split(".").size > 1) {
                sanBuilder.addName(GeneralName(GeneralName.dNSName, "*.${hostname.substringAfter(".")}"))
            }
            addExtension(Extension.subjectAlternativeName, false, sanBuilder.build())
        }

        val signer = JcaContentSignerBuilder(SIGNATURE_ALGORITHM).build(caPrivateKey)
        val leafCert = JcaX509CertificateConverter().getCertificate(builder.build(signer))
        val result = Pair(leafCert, leafKeyPair.private as PrivateKey)
        leafCertCache[hostname] = result
        return result
    }

    fun exportCaCertPem(): String {
        val encoded = android.util.Base64.encodeToString(caCert.encoded, android.util.Base64.DEFAULT)
        return "-----BEGIN CERTIFICATE-----\n$encoded-----END CERTIFICATE-----\n"
    }
}
