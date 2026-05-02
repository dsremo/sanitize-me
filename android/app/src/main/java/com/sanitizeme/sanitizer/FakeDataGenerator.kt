package com.sanitizeme.sanitizer

import java.security.SecureRandom
import java.util.UUID

/**
 * Generates convincing fake data for POISON mode.
 * Instead of "***", the trackers receive plausible-but-wrong data,
 * actively polluting their user profiles.
 */
class FakeDataGenerator(private val random: SecureRandom) {

    private val fakeNames = listOf(
        "Alex Rivera", "Jordan Chen", "Sam Patel", "Casey Morgan",
        "Drew Wilson", "Morgan Blake", "Taylor Singh", "Quinn Lee"
    )

    private val fakeCities = listOf(
        "Springfield", "Shelbyville", "Portland", "Austin",
        "Denver", "Nashville", "Columbus", "Louisville"
    )

    private val fakeDomains = listOf(
        "tempmail.org", "throwaway.io", "guerrillamail.com", "mailnull.com"
    )

    fun generate(key: String, original: Any): Any {
        val lower = key.lowercase()
        return when {
            lower.contains("email") -> fakeEmail()
            lower.contains("phone") || lower.contains("mobile") -> fakePhone()
            lower.contains("name") -> fakeName()
            lower.contains("lat") || lower.contains("latitude") -> fakeLatitude()
            lower.contains("lng") || lower.contains("lon") || lower.contains("longitude") -> fakeLongitude()
            lower.contains("ip") -> fakeIp()
            lower.contains("imei") -> fakeImei()
            lower.contains("mac") -> fakeMac()
            lower.contains("device_id") || lower.contains("deviceid") ||
                    lower.contains("android_id") || lower.contains("gaid") ||
                    lower.contains("idfa") || lower.contains("advertising") -> fakeUuid()
            lower.contains("age") -> (18..65).random(random)
            lower.contains("gender") -> listOf("male", "female", "other").random(random)
            lower.contains("city") -> fakeCities.random(random)
            lower.contains("zip") || lower.contains("postal") -> fakeZip()
            lower.contains("session") || lower.contains("token") -> fakeToken()
            else -> when (original) {
                is String -> fakeToken()
                is Int, is Long -> random.nextInt(9999).toLong()
                is Double -> random.nextDouble() * 100
                is Boolean -> random.nextBoolean()
                else -> "***"
            }
        }
    }

    private fun fakeEmail(): String {
        val user = listOf("user", "hello", "contact", "info", "temp").random(random)
        val num = random.nextInt(9999)
        val domain = fakeDomains.random(random)
        return "${user}${num}@${domain}"
    }

    private fun fakePhone(): String {
        val area = (200..999).random(random)
        val mid = (200..999).random(random)
        val end = (1000..9999).random(random)
        return "+1${area}${mid}${end}"
    }

    private fun fakeName(): String = fakeNames.random(random)

    private fun fakeLatitude(): Double = -90.0 + random.nextDouble() * 180.0

    private fun fakeLongitude(): Double = -180.0 + random.nextDouble() * 360.0

    private fun fakeIp(): String = "${random.nextInt(223) + 1}.${random.nextInt(255)}." +
            "${random.nextInt(255)}.${random.nextInt(255)}"

    private fun fakeImei(): String = (0 until 15).map { random.nextInt(10) }.joinToString("")

    private fun fakeMac(): String = (0 until 6)
        .map { String.format("%02X", random.nextInt(256)) }
        .joinToString(":")

    private fun fakeUuid(): String = UUID.randomUUID().toString()

    private fun fakeZip(): String = String.format("%05d", random.nextInt(99999))

    private fun fakeToken(): String = UUID.randomUUID().toString().replace("-", "")

    private fun IntRange.random(rng: SecureRandom): Int = rng.nextInt(last - first + 1) + first

    private fun <T> List<T>.random(rng: SecureRandom): T = this[rng.nextInt(size)]
}
