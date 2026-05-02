package com.sanitizeme.identity

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.room.*
import kotlinx.coroutines.flow.Flow
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

// ── Room Entity ──────────────────────────────────────────────────────────────

@Entity(tableName = "vault_entries")
data class VaultEntry(
    @PrimaryKey val id: String,                // UUID
    val label: String,                         // e.g. "Google - throwaway#1"
    val service: String,                       // e.g. "google.com"
    val encryptedEmail: String,
    val encryptedPassword: String,
    val emailIv: String,                       // Base64 IV for AES-GCM
    val passwordIv: String,
    val isTemporary: Boolean = true,
    val createdAt: Long = System.currentTimeMillis(),
    val rotateAfter: Long = System.currentTimeMillis() + 30L * 24 * 60 * 60 * 1000, // 30 days
    val lastRotated: Long = 0,
    val breachDetected: Boolean = false,
    val notes: String = ""
)

@Dao
interface VaultDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(entry: VaultEntry)

    @Update
    suspend fun update(entry: VaultEntry)

    @Delete
    suspend fun delete(entry: VaultEntry)

    @Query("SELECT * FROM vault_entries ORDER BY createdAt DESC")
    fun getAll(): Flow<List<VaultEntry>>

    @Query("SELECT * FROM vault_entries WHERE rotateAfter < :now AND isTemporary = 1")
    suspend fun getDueForRotation(now: Long = System.currentTimeMillis()): List<VaultEntry>

    @Query("SELECT * FROM vault_entries WHERE id = :id")
    suspend fun getById(id: String): VaultEntry?

    @Query("SELECT * FROM vault_entries WHERE service LIKE :query OR label LIKE :query")
    fun search(query: String): Flow<List<VaultEntry>>

    @Query("UPDATE vault_entries SET breachDetected = 1 WHERE encryptedEmail = :encEmail")
    suspend fun markBreached(encEmail: String)
}

@Database(entities = [VaultEntry::class], version = 1, exportSchema = false)
abstract class VaultDatabase : RoomDatabase() {
    abstract fun vaultDao(): VaultDao

    companion object {
        @Volatile private var instance: VaultDatabase? = null
        fun get(context: Context) = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(
                context.applicationContext,
                VaultDatabase::class.java,
                "sanitizeme_vault.db"
            ).build().also { instance = it }
        }
    }
}

// ── Vault ────────────────────────────────────────────────────────────────────

/**
 * Encrypted credential vault using Android Keystore + AES-256-GCM.
 *
 * Keys never leave the hardware-backed secure element.
 * Each field (email, password) is encrypted with a unique IV.
 * Biometric authentication gate is handled at the UI layer.
 */
class PasswordVault(private val context: Context) {

    companion object {
        private const val TAG = "PasswordVault"
        private const val KEYSTORE_ALIAS = "sanitizeme_vault_key"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val GCM_TAG_LENGTH = 128
    }

    private val dao = VaultDatabase.get(context).vaultDao()
    private val random = SecureRandom()

    init {
        ensureKeyExists()
    }

    // ── Keystore Setup ───────────────────────────────────────────────────────

    private fun ensureKeyExists() {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        if (ks.containsAlias(KEYSTORE_ALIAS)) return

        val keyGen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        keyGen.init(
            KeyGenParameterSpec.Builder(
                KEYSTORE_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setUserAuthenticationRequired(false)  // Set true to require biometric per-use
                .build()
        )
        keyGen.generateKey()
        Log.i(TAG, "Vault key generated in Android Keystore")
    }

    private fun getKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        return (ks.getEntry(KEYSTORE_ALIAS, null) as KeyStore.SecretKeyEntry).secretKey
    }

    // ── Crypto ───────────────────────────────────────────────────────────────

    private fun encrypt(plaintext: String): Pair<String, String> {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getKey())
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plaintext.toByteArray(Charsets.UTF_8))
        return Pair(
            Base64.encodeToString(ciphertext, Base64.NO_WRAP),
            Base64.encodeToString(iv, Base64.NO_WRAP)
        )
    }

    fun decrypt(encryptedB64: String, ivB64: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        val iv = Base64.decode(ivB64, Base64.NO_WRAP)
        cipher.init(Cipher.DECRYPT_MODE, getKey(), GCMParameterSpec(GCM_TAG_LENGTH, iv))
        val plaintext = cipher.doFinal(Base64.decode(encryptedB64, Base64.NO_WRAP))
        return String(plaintext, Charsets.UTF_8)
    }

    // ── CRUD ─────────────────────────────────────────────────────────────────

    suspend fun store(
        label: String,
        service: String,
        email: String,
        password: String,
        isTemporary: Boolean = true,
        rotateDays: Int = 30
    ): VaultEntry {
        val (encEmail, emailIv) = encrypt(email)
        val (encPwd, pwdIv) = encrypt(password)

        val entry = VaultEntry(
            id = java.util.UUID.randomUUID().toString(),
            label = label,
            service = service,
            encryptedEmail = encEmail,
            encryptedPassword = encPwd,
            emailIv = emailIv,
            passwordIv = pwdIv,
            isTemporary = isTemporary,
            rotateAfter = System.currentTimeMillis() + rotateDays * 86400_000L
        )
        dao.insert(entry)
        Log.i(TAG, "Stored credentials for: $label")
        return entry
    }

    suspend fun retrieve(entry: VaultEntry): PlainCredential {
        return PlainCredential(
            email = decrypt(entry.encryptedEmail, entry.emailIv),
            password = decrypt(entry.encryptedPassword, entry.passwordIv)
        )
    }

    suspend fun updatePassword(entry: VaultEntry, newPassword: String) {
        val (encPwd, pwdIv) = encrypt(newPassword)
        dao.update(entry.copy(
            encryptedPassword = encPwd,
            passwordIv = pwdIv,
            lastRotated = System.currentTimeMillis(),
            rotateAfter = System.currentTimeMillis() + 30 * 86400_000L
        ))
        Log.i(TAG, "Password rotated for: ${entry.label}")
    }

    suspend fun delete(entry: VaultEntry) = dao.delete(entry)

    fun getAllFlow() = dao.getAll()

    fun searchFlow(query: String) = dao.search("%$query%")

    suspend fun getDueForRotation() = dao.getDueForRotation()

    // ── Password Generation ──────────────────────────────────────────────────

    fun generateStrongPassword(
        length: Int = 20,
        includeSymbols: Boolean = true
    ): String {
        val lower = "abcdefghjkmnpqrstuvwxyz"
        val upper = "ABCDEFGHJKMNPQRSTUVWXYZ"
        val digits = "23456789"
        val symbols = if (includeSymbols) "!@#\$%^&*-_=+" else ""
        val all = lower + upper + digits + symbols

        // Guarantee at least one of each category
        val pwd = mutableListOf(
            lower[random.nextInt(lower.length)],
            upper[random.nextInt(upper.length)],
            digits[random.nextInt(digits.length)]
        )
        if (includeSymbols) pwd.add(symbols[random.nextInt(symbols.length)])

        repeat(length - pwd.size) { pwd.add(all[random.nextInt(all.length)]) }
        pwd.shuffle(random)
        return pwd.joinToString("")
    }

    data class PlainCredential(val email: String, val password: String)
}
