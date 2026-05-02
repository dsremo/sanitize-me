package com.sanitizeme

import android.app.Application
import android.util.Log
import com.sanitizeme.identity.RotationScheduler
import com.sanitizeme.mitm.CertificateAuthority
import com.sanitizeme.mitm.TlsMitmInterceptor

class SanitizeApp : Application() {

    companion object {
        private const val TAG = "SanitizeApp"
        lateinit var instance: SanitizeApp
            private set
    }

    lateinit var certificateAuthority: CertificateAuthority
        private set

    override fun onCreate() {
        super.onCreate()
        instance = this

        Log.i(TAG, "SanitizeMe initializing...")

        // Initialize local CA for TLS MitM
        certificateAuthority = CertificateAuthority(this)
        TlsMitmInterceptor.init(certificateAuthority)

        // Schedule all background workers
        RotationScheduler(this).scheduleAll()

        Log.i(TAG, "SanitizeMe ready")
    }
}
