package com.riyadmondol2006.taskfern.backup

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.work.BackoffPolicy
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.riyadmondol2006.taskfern.TaskfernApp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.security.KeyStore
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal class SnapshotSyncSettings(private val context: Context) {
    private val preferences = context.getSharedPreferences("snapshot_sync_background", Context.MODE_PRIVATE)
    val enabled: Boolean get() = preferences.contains("ciphertext")
    val endpoint: String? get() = preferences.getString("endpoint", null)
    val status: String? get() = preferences.getString("status", null)

    suspend fun enable(endpoint: String, token: String) = withContext(Dispatchers.IO) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        val key = key() ?: KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).run {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
            generateKey()
        }
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(endpoint.toByteArray())
        val encrypted = cipher.doFinal(token.toByteArray())
        if (!preferences.edit().putString("endpoint", endpoint)
                .putString("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
                .putString("ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP))
                .remove("status").remove("schedule_version").commit()
        ) throw IOException("Could not save background synchronization settings")
        ensureScheduled()
    }

    suspend fun ensureScheduled() = withContext(Dispatchers.IO) {
        if (!enabled || preferences.getInt("schedule_version", 0) >= SCHEDULE_VERSION) return@withContext
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            ALIAS, ExistingPeriodicWorkPolicy.UPDATE,
            PeriodicWorkRequestBuilder<SnapshotSyncWorker>(30, TimeUnit.MINUTES)
                .setBackoffCriteria(BackoffPolicy.LINEAR, 30, TimeUnit.SECONDS)
                .build(),
        ).result.get()
        if (enabled) preferences.edit().putInt("schedule_version", SCHEDULE_VERSION).apply()
    }

    suspend fun disable() = withContext(Dispatchers.IO) {
        if (!preferences.edit().clear().commit()) throw IOException("Could not clear synchronization settings")
        WorkManager.getInstance(context).cancelUniqueWork(ALIAS)
    }

    fun credentials(): Pair<String, String>? {
        val values = preferences.all
        val endpoint = values["endpoint"] as? String ?: return null
        val iv = values["iv"] as? String ?: return null
        val encrypted = values["ciphertext"] as? String ?: return null
        val key = key() ?: return null
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)))
        cipher.updateAAD(endpoint.toByteArray())
        return endpoint to cipher.doFinal(Base64.decode(encrypted, Base64.NO_WRAP)).toString(Charsets.UTF_8)
    }

    fun record(status: String) {
        if (enabled) preferences.edit().putString("status", status).apply()
    }

    private fun key(): SecretKey? = KeyStore.getInstance(STORE).run {
        load(null)
        getKey(ALIAS, null) as? SecretKey
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "taskfern-snapshot-sync"
        const val SCHEDULE_VERSION = 1
    }
}

class SnapshotSyncWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val app = applicationContext as TaskfernApp
        val settings = SnapshotSyncSettings(app)
        try {
            val (endpoint, token) = settings.credentials() ?: return@withContext Result.success()
            val conflict = SnapshotSync(app, app.container).synchronize(endpoint, token)
            settings.record(if (conflict == null) "synced" else "conflict")
            Result.success()
        } catch (e: CancellationException) {
            throw e
        } catch (_: IOException) {
            settings.record("retry")
            // After a prolonged outage, keep trying every normal period instead
            // of allowing WorkManager's backoff to grow to several hours.
            if (runAttemptCount < 3) Result.retry() else Result.success()
        } catch (_: Exception) {
            settings.record("error")
            Result.failure()
        }
    }
}
