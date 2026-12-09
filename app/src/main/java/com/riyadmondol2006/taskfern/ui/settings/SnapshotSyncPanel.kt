package com.riyadmondol2006.taskfern.ui.settings

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.riyadmondol2006.taskfern.R
import com.riyadmondol2006.taskfern.TaskfernApp
import com.riyadmondol2006.taskfern.backup.SnapshotSync
import com.riyadmondol2006.taskfern.backup.SnapshotSyncSettings
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

@Composable
internal fun SnapshotSyncPanel(enabled: Boolean) {
    val context = LocalContext.current.applicationContext as TaskfernApp
    val sync = remember(context) { SnapshotSync(context, context.container) }
    val background = remember(context) { SnapshotSyncSettings(context) }
    val scope = rememberCoroutineScope()
    var endpoint by rememberSaveable { mutableStateOf(background.endpoint.orEmpty()) }
    var token by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<Int?>(null) }
    var backgroundEnabled by remember { mutableStateOf(background.enabled) }
    var backgroundStatus by remember { mutableStateOf(background.status) }
    var conflict by remember { mutableStateOf<SnapshotSync.Conflict?>(null) }
    var recoveryAvailable by remember { mutableStateOf(false) }
    LaunchedEffect(busy) {
        if (!busy) recoveryAvailable = sync.hasRecovery()
    }
    val exportRecovery = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        if (uri != null) scope.launch {
            try {
                sync.exportRecovery(uri)
                status = R.string.sync_recovery_exported
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status = R.string.sync_recovery_failed
            }
        }
    }

    fun run(resolution: Pair<SnapshotSync.Conflict, SnapshotSync.Choice>? = null, enableBackground: Boolean = false) {
        busy = true
        scope.launch {
            try {
                val credentials = if (token.isNotBlank()) endpoint.trim() to token else {
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { background.credentials() }
                        ?: error("No synchronization credentials")
                }
                conflict = sync.synchronize(credentials.first, credentials.second, resolution)
                status = if (conflict == null) R.string.sync_done else null
                if (conflict == null && enableBackground) {
                    background.enable(credentials.first, credentials.second)
                    backgroundEnabled = true
                    token = ""
                }
                if (conflict == null && backgroundEnabled) {
                    background.record("synced")
                    backgroundStatus = background.status
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status = R.string.sync_failed
            } finally {
                busy = false
            }
        }
    }

    SettingsGroup(stringResource(R.string.sync_title)) {
        Column(Modifier.fillMaxWidth().padding(16.dp)) {
            OutlinedTextField(endpoint, { endpoint = it }, Modifier.fillMaxWidth(),
                label = { Text("https://…/v1/snapshot") }, singleLine = true, enabled = !busy)
            OutlinedTextField(token, { token = it }, Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.sync_token)) }, singleLine = true, enabled = !busy,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                visualTransformation = PasswordVisualTransformation())
            Button(onClick = { run() }, enabled = enabled && !busy && endpoint.isNotBlank() &&
                (token.isNotBlank() || backgroundEnabled && endpoint == background.endpoint)) {
                Text(stringResource(R.string.sync_now))
            }
            if (backgroundEnabled) {
                TextButton(onClick = {
                    busy = true
                    scope.launch {
                        try {
                            background.disable()
                            backgroundEnabled = false
                            backgroundStatus = null
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            status = R.string.sync_failed
                        } finally {
                            busy = false
                        }
                    }
                }, enabled = enabled && !busy) { Text(stringResource(R.string.sync_background_stop)) }
            } else {
                TextButton(onClick = { run(enableBackground = true) },
                    enabled = enabled && !busy && endpoint.isNotBlank() && token.isNotBlank()
                ) { Text(stringResource(R.string.sync_background_start)) }
            }
            if (backgroundStatus == "conflict") Text(stringResource(R.string.sync_background_conflict))
            if (recoveryAvailable) {
                TextButton(onClick = { exportRecovery.launch("taskfern-sync-recovery.json") }, enabled = enabled && !busy) {
                    Text(stringResource(R.string.sync_export_recovery))
                }
            }
            status?.let { Text(stringResource(it)) }
        }
    }
    conflict?.takeUnless { busy }?.let { version ->
        AlertDialog(
            onDismissRequest = { conflict = null },
            title = { Text(stringResource(R.string.sync_conflict)) },
            text = { Text(stringResource(R.string.sync_conflict_message)) },
            confirmButton = {
                TextButton(onClick = { conflict = null; run(version to SnapshotSync.Choice.DEVICE) }) {
                    Text(stringResource(R.string.sync_keep_device))
                }
            },
            dismissButton = {
                TextButton(
                    onClick = { conflict = null; run(version to SnapshotSync.Choice.SERVER) },
                    enabled = version.remoteRevision != "\"0\"",
                ) { Text(stringResource(R.string.sync_keep_server)) }
            },
        )
    }
}
