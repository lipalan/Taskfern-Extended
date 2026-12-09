package com.riyadmondol2006.taskfern.backup

import android.content.Context
import android.net.Uri
import androidx.room.withTransaction
import com.riyadmondol2006.taskfern.AppContainer
import com.riyadmondol2006.taskfern.university.LessonReminder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.URI
import java.security.MessageDigest
import javax.net.ssl.HttpsURLConnection

class SnapshotSync(private val context: Context, private val container: AppContainer) {
    private val state = context.getSharedPreferences("snapshot_sync", Context.MODE_PRIVATE)
    private val rescue = context.noBackupFilesDir.resolve("sync-conflicts")
    private val store = BackupStore(container.database)

    data class Conflict(val remoteRevision: String, val localHash: String)
    enum class Choice { DEVICE, SERVER }

    private fun latestRecovery() = rescue.listFiles()?.filter { it.extension == "json" }
        ?.maxByOrNull { it.lastModified() }

    suspend fun hasRecovery() = withContext(Dispatchers.IO) { latestRecovery() != null }

    suspend fun exportRecovery(uri: Uri) = withContext(Dispatchers.IO) {
        lock.withLock {
            val file = latestRecovery() ?: throw IOException("No recovery copy")
            val output = context.contentResolver.openOutputStream(uri, "wt")
                ?: throw IOException("Could not open recovery destination")
            output.use { target -> file.inputStream().use { it.copyTo(target) } }
        }
    }

    suspend fun synchronize(
        endpoint: String,
        token: String,
        resolution: Pair<Conflict, Choice>? = null,
    ): Conflict? = withContext(Dispatchers.IO) {
        lock.withLock {
            val uri = URI(endpoint.trim()).normalize()
            require(uri.scheme == "https" && uri.host != null && uri.userInfo == null &&
                uri.query == null && uri.fragment == null && uri.path.endsWith("/v1/snapshot"))
            require(token.length >= 32 && token.all { it in 'a'..'z' || it in 'A'..'Z' || it in '0'..'9' })
            val key = uri.toASCIIString()
            val local = capture()
            val localHash = hash(local)
            val remote = request(uri, token)
            val remoteFile = remote.body?.let {
                (BackupCodec.decode(it) as? BackupReadResult.Success)?.file
                    ?: throw IOException("Invalid snapshot")
            }
            val conflict = Conflict(remote.revision, localHash)
            if (resolution != null && resolution.first != conflict) return@withLock conflict
            val previousHash = state.getString("$key:hash", null)
            val previousRevision = state.getString("$key:revision", null)

            val choice = resolution?.second ?: when {
                remoteFile == null && previousRevision == null -> Choice.DEVICE
                remoteFile != null && BackupCodec.encode(remoteFile) == local -> {
                    record(key, localHash, remote.revision)
                    return@withLock null
                }
                remote.revision == previousRevision && localHash != previousHash -> Choice.DEVICE
                remote.revision == previousRevision -> return@withLock null
                remoteFile != null && localHash == previousHash -> Choice.SERVER
                remoteFile != null && previousRevision != null -> {
                    val candidate = request(uri, token, previousRevision, local, "POST")
                    val candidateBody = candidate.body ?: return@withLock conflict
                    val merged = (BackupCodec.decode(candidateBody) as? BackupReadResult.Success)?.file
                        ?: return@withLock conflict
                    val incoming = BackupMapper.fromBackup(merged)
                    val lessons = merged.universityLessons?.map(SyncLesson::toLesson)
                    val saved = request(uri, token, candidate.revision, candidateBody)
                    applyRemote(key, localHash, saved.revision, incoming, lessons)
                    return@withLock null
                }
                else -> return@withLock conflict
            }
            when (choice) {
                Choice.DEVICE -> {
                    if (resolution != null && remote.body != null) preserve(remote.body)
                    val saved = request(uri, token, remote.revision, local)
                    record(key, localHash, saved.revision)
                }
                Choice.SERVER -> {
                    if (remoteFile == null) throw IOException("The server has no snapshot")
                    applyRemote(
                        key, localHash, remote.revision, BackupMapper.fromBackup(remoteFile),
                        remoteFile.universityLessons?.map(SyncLesson::toLesson),
                        local.takeIf { resolution != null },
                    )
                }
            }
            null
        }
    }

    private suspend fun applyRemote(
        key: String,
        localHash: String,
        revision: String,
        incoming: DatabaseSnapshot,
        lessons: List<com.riyadmondol2006.taskfern.university.Lesson>?,
        recovery: String? = null,
    ) {
        val applied = container.database.withTransaction {
            if (hash(capture()) != localHash) return@withTransaction null
            recovery?.let(::preserve)
            store.replace(incoming)
            lessons?.let {
                require(it.distinctBy { lesson -> lesson.id }.size == it.size)
                container.database.universityDao().clearForSync()
                container.database.universityDao().upsert(it)
            }
            hash(capture())
        } ?: throw IOException("Local data changed; retry synchronization")
        record(key, applied, revision)
        container.reminders.rescheduleAll(catchUp = false)
        LessonReminder.arm(context)
        container.widgets.refreshAll()
        container.scheduleDailyWork()
    }

    private suspend fun capture(): String = container.database.withTransaction {
        val lessons = container.database.universityDao().exportForSync().map(::SyncLesson)
        val file = BackupMapper.toBackup(store.snapshot(), null, 0, "")
        BackupCodec.encode(file.copy(universityLessons = lessons.takeIf { it.isNotEmpty() }))
    }

    private fun preserve(snapshot: String) {
        rescue.mkdirs()
        val file = java.io.File.createTempFile("snapshot-", ".tmp", rescue)
        try {
            file.outputStream().use {
                it.write(snapshot.toByteArray())
                it.fd.sync()
            }
            if (!file.renameTo(file.resolveSibling("${file.nameWithoutExtension}.json"))) {
                throw IOException("Could not save recovery copy")
            }
        } finally {
            file.delete()
        }
    }

    private fun record(key: String, hash: String, revision: String) {
        if (!state.edit().putString("$key:hash", hash).putString("$key:revision", revision).commit()) {
            throw IOException("Could not save synchronization state")
        }
    }

    private data class Remote(val revision: String, val body: String?)

    private fun request(
        uri: URI, token: String, revision: String? = null, body: String? = null,
        method: String = if (body == null) "GET" else "PUT",
    ): Remote {
        val connection = uri.toURL().openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10_000
            connection.readTimeout = 20_000
            connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                val bytes = body.toByteArray()
                require(bytes.size <= LIMIT)
                connection.requestMethod = method
                connection.doOutput = true
                connection.setRequestProperty("If-Match", revision)
                connection.setRequestProperty("Content-Type", "application/json")
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.outputStream.use { it.write(bytes) }
            }
            val status = connection.responseCode
            if (method == "POST" && (status == 409 || status == 501)) return Remote("", null)
            if (status != 200 && status != 204) throw IOException("Synchronization HTTP $status")
            val tag = connection.getHeaderField("ETag") ?: throw IOException("Missing revision")
            val text = if (status == 200) connection.inputStream.use { input ->
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    if (output.size() + count > LIMIT) throw IOException("Snapshot is too large")
                    output.write(buffer, 0, count)
                }
                output.toString("UTF-8")
            } else null
            return Remote(tag, text)
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val LIMIT = 16 * 1024 * 1024
        val lock = Mutex()
        fun hash(value: String) = MessageDigest.getInstance("SHA-256")
            .digest(value.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
