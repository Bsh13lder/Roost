package app.roost.roost_mobile

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.webkit.MimeTypeMap
import androidx.core.content.FileProvider
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File

/// Files in the chat (lib/media/file_source.dart): `pick` opens the phone's
/// document picker (several files, only the kinds Roost reads) and returns
/// each as {name, bytes}, or {name, tooBig} past 25 MB; `open` saves bytes in
/// the app's cache `files` folder (no storage permission, the cache is the app's
/// own) and opens them with the phone's viewer through the FileProvider.
class FilesChannel(private val activity: Activity, private val onUi: (Runnable) -> Unit) {
    companion object {
        const val REQUEST_PICK = 7301
        private const val MAX_BYTES = 25L * 1024 * 1024
        private const val FOLDER = "files"
        private const val MAX_NAME = 100
        private val TYPES = arrayOf(
            "application/pdf",
            "text/plain",
            "text/markdown",
            "text/csv",
            "text/comma-separated-values",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "image/*",
            "application/octet-stream",
        )
    }

    private var pending: MethodChannel.Result? = null

    // What another app shared, read as soon as it arrives (the grant on its
    // content addresses is temporary); handed to Dart once by `shared`.
    private var shareRead: java.util.concurrent.Future<Map<String, Any>>? = null
    private val reader = java.util.concurrent.Executors.newSingleThreadExecutor()

    fun handle(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "pick" -> pick(result)
            "shared" -> shared(result)
            "open" -> open(call.argument<String>("name"), call.argument<ByteArray>("bytes"), result, false)
            "share" -> open(call.argument<String>("name"), call.argument<ByteArray>("bytes"), result, true)
            else -> result.notImplemented()
        }
    }

    private fun pick(result: MethodChannel.Result) {
        if (pending != null) {
            result.error("busy", "Another file picker is already open.", null)
            return
        }
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType("*/*")
            .putExtra(Intent.EXTRA_MIME_TYPES, TYPES)
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        pending = result
        try {
            activity.startActivityForResult(intent, REQUEST_PICK)
        } catch (e: ActivityNotFoundException) {
            pending = null
            result.error("no-picker", "This phone has no file picker.", null)
        }
    }

    /// Called from MainActivity.onActivityResult; true when it was ours.
    fun onResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != REQUEST_PICK) return false
        val result = pending ?: return true
        pending = null
        // Reading can take a while: off the main thread, answered on it.
        Thread {
            try {
                val uris = if (resultCode != Activity.RESULT_OK || data == null) emptyList() else uris(data)
                val files = uris.map { read(it) }
                onUi(Runnable { result.success(files) })
            } catch (e: Exception) {
                onUi(Runnable { result.error("read-failed", "Couldn't read that file.", null) })
            }
        }.start()
        return true
    }

    /// Called from MainActivity at start and onNewIntent: a SEND or SEND_MULTIPLE
    /// is read now, on a worker thread, and kept for the next `shared`.
    fun onIntent(intent: Intent?) {
        val action = intent?.action
        if (intent == null || (action != Intent.ACTION_SEND && action != Intent.ACTION_SEND_MULTIPLE)) return
        // Roost brought back from Recents replays its old intent: not a new share.
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        val uris = sharedUris(intent)
        val text = if (uris.isEmpty()) (intent.getStringExtra(Intent.EXTRA_TEXT) ?: "") else ""
        shareRead = reader.submit<Map<String, Any>> {
            // One that can't be read is named and marked, never the whole share lost.
            mapOf("files" to uris.map { readOrFail(it) }, "text" to text)
        }
        // This share is ours now; a later start must not see it again.
        activity.intent = Intent()
    }

    private fun readOrFail(uri: Uri): Map<String, Any> {
        // Only content from another app's provider: a file:// address could be
        // Roost's own private files.
        if (uri.scheme != "content") return mapOf("name" to nameOf(uri), "failed" to true)
        // The name first, so a read that fails still says which file it was.
        val shown = displayName(uri) ?: "a file"
        return try {
            read(uri)
        } catch (e: Exception) {
            mapOf("name" to shown, "failed" to true)
        }
    }

    private fun nameOf(uri: Uri): String =
        (uri.lastPathSegment ?: "").substringAfterLast('/').ifEmpty { "a file" }

    /// The provider's own name for the file, or null when it won't say.
    private fun displayName(uri: Uri): String? = try {
        activity.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            val n = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (c.moveToFirst() && n >= 0) c.getString(n)?.takeIf { it.isNotBlank() } else null
        }
    } catch (e: Exception) {
        null
    }

    @Suppress("DEPRECATION")
    private fun sharedUris(intent: Intent): List<Uri> {
        val found = LinkedHashSet<Uri>()
        if (intent.action == Intent.ACTION_SEND) {
            (intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))?.let { found.add(it) }
        } else {
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM)?.let { found.addAll(it) }
        }
        intent.clipData?.let { clip -> (0 until clip.itemCount).forEach { clip.getItemAt(it).uri?.let(found::add) } }
        return found.toList()
    }

    /// Answers once with what was shared since the last ask, then forgets it.
    private fun shared(result: MethodChannel.Result) {
        val job = shareRead
        shareRead = null
        if (job == null) {
            result.success(null)
            return
        }
        Thread {
            try {
                val value = job.get()
                onUi(Runnable { result.success(value) })
            } catch (e: Exception) {
                onUi(Runnable { result.success(null) })
            }
        }.start()
    }

    private fun uris(data: Intent): List<Uri> {
        val clip = data.clipData
        if (clip != null) return (0 until clip.itemCount).map { clip.getItemAt(it).uri }
        return listOfNotNull(data.data)
    }

    private fun read(uri: Uri): Map<String, Any> {
        var name = "File"
        var size = -1L
        activity.contentResolver.query(uri, null, null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val n = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val s = c.getColumnIndex(OpenableColumns.SIZE)
                if (n >= 0) name = c.getString(n) ?: name
                if (s >= 0 && !c.isNull(s)) size = c.getLong(s)
            }
        }
        name = withExtension(name, activity.contentResolver.getType(uri))
        if (size > MAX_BYTES) return mapOf("name" to name, "tooBig" to true)
        val stream = activity.contentResolver.openInputStream(uri) ?: throw IllegalStateException("no stream")
        stream.use {
            val out = java.io.ByteArrayOutputStream()
            val buf = ByteArray(64 * 1024)
            while (true) {
                val n = it.read(buf)
                if (n < 0) break
                out.write(buf, 0, n)
                if (out.size() > MAX_BYTES) return mapOf("name" to name, "tooBig" to true)
            }
            return mapOf("name" to name, "bytes" to out.toByteArray())
        }
    }

    /// A shared picture may arrive named "image" with its kind only in the type.
    private fun withExtension(name: String, mime: String?): String {
        if (name.substringAfterLast('.', "").isNotEmpty() || mime == null) return name
        val ext = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: return name
        return "$name.$ext"
    }

    private fun open(name: String?, bytes: ByteArray?, result: MethodChannel.Result, share: Boolean) {
        if (name == null || bytes == null) {
            result.error("bad-file", "Couldn't open that file.", null)
            return
        }
        val safe = safeName(name)
        // Up to 25 MB: written off the main thread, answered on it.
        Thread {
            try {
                val folder = File(activity.cacheDir, FOLDER).apply { mkdirs() }
                val file = File(folder, safe)
                file.writeBytes(bytes)
                val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.updates", file)
                val ext = safe.substringAfterLast('.', "").lowercase()
                val type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: "*/*"
                // A fetched file of any kind goes to the share sheet (save it, send it on), never a viewer.
                val intent = if (share) {
                    Intent.createChooser(
                        Intent(Intent.ACTION_SEND).setType(type).putExtra(Intent.EXTRA_STREAM, uri)
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
                        null,
                    ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                } else {
                    Intent(Intent.ACTION_VIEW)
                        .setDataAndType(uri, type)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                onUi(Runnable {
                    try {
                        activity.startActivity(intent)
                        result.success(null)
                    } catch (e: ActivityNotFoundException) {
                        result.error("no-viewer", "This phone has no app that opens this kind of file.", null)
                    } catch (e: Exception) {
                        result.error("open-failed", "Couldn't open this file.", null)
                    }
                })
            } catch (e: Exception) {
                onUi(Runnable { result.error("open-failed", "Couldn't open this file.", null) })
            }
        }.start()
    }

    /// A plain file name: no folders, never empty or only dots, short enough
    /// for the phone, keeping its extension.
    private fun safeName(name: String): String {
        var n = name.substringAfterLast('/').replace(Regex("[^A-Za-z0-9._ ()-]"), "_")
        if (n.all { it == '.' || it == ' ' }) n = "file"
        if (n.length > MAX_NAME) {
            val dot = n.lastIndexOf('.')
            val ext = if (dot > 0 && n.length - dot <= 16) n.substring(dot) else ""
            n = n.substring(0, MAX_NAME - ext.length) + ext
        }
        return n
    }
}
