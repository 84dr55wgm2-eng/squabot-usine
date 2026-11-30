package fr.squabot.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** Mise à jour depuis l'appli : télécharge la dernière version puis ouvre l'installeur d'Android
 *  (une seule confirmation : « Mettre à jour »). */
object MiseAJour {
    /** Télécharge l'APK (suit les redirections de GitHub). progres : 0..1. Renvoie le fichier. */
    fun telecharger(ctx: Context, progres: (Float) -> Unit): File {
        var url = URL(Depot.URL_APK)
        var c: HttpURLConnection
        var sauts = 0
        while (true) {
            c = url.openConnection() as HttpURLConnection
            c.instanceFollowRedirects = false; c.connectTimeout = 20000; c.readTimeout = 60000
            val code = c.responseCode
            if (code in 300..399 && sauts < 6) { url = URL(url, c.getHeaderField("Location")); sauts++; continue }
            if (code != 200) error("Téléchargement : $code")
            break
        }
        val total = c.contentLengthLong.takeIf { it > 0 } ?: -1L
        val dossier = File(ctx.cacheDir, "maj").apply { mkdirs() }
        val f = File(dossier, "Squabot.apk")
        c.inputStream.use { entree ->
            f.outputStream().use { sortie ->
                val tampon = ByteArray(64 * 1024); var lu = 0L
                while (true) {
                    val n = entree.read(tampon); if (n < 0) break
                    sortie.write(tampon, 0, n); lu += n
                    if (total > 0) progres(lu.toFloat() / total)
                }
            }
        }
        return f
    }

    /** Ouvre l'installeur d'Android. Si Android demande d'autoriser Squabot à installer, ouvre ce réglage. */
    fun installer(ctx: Context, apk: File) {
        if (Build.VERSION.SDK_INT >= 26 && !ctx.packageManager.canRequestPackageInstalls()) {
            ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        }
        val uri = FileProvider.getUriForFile(ctx, "fr.squabot.app.fichiers", apk)
        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
