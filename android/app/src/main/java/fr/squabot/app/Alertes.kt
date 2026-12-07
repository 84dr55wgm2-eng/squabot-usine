package fr.squabot.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

/** Notifications de l'appli elle-même (plus besoin de ntfy) : à chaque nouvel état, on compare avec ce qu'on a
 *  déjà signalé et on prévient seulement de ce qui est nouveau. Le premier passage ne fait que mémoriser. */
object Alertes {
    private const val CANAL = "squabot"
    private val PALIERS = listOf(100, 1000, 10_000, 100_000, 1_000_000)

    fun canal(ctx: Context) {
        if (Build.VERSION.SDK_INT >= 26) ctx.getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CANAL, "Squabot", NotificationManager.IMPORTANCE_DEFAULT)
                .apply { description = "Vidéos en ligne, à relire, qui démarrent fort" })
    }

    private fun nom(e: Etat, compte: String) = e.chaine(compte)?.nom ?: compte

    /** Ce qui mérite une notification dans cet état : clé unique → (titre, texte). */
    private fun evenements(e: Etat): Map<String, Pair<String, String>> {
        val m = LinkedHashMap<String, Pair<String, String>>()
        for (v in e.dernieres) {
            if (v.etape == "publiee") m["enligne:${v.id}"] = "✅ En ligne · ${nom(e, v.compte)}" to v.titre
            val vues = v.vues ?: continue
            for (p in PALIERS) if (vues >= p)
                m["vues:${v.id}:$p"] = "🔥 ${"%,d".format(p).replace(',', ' ')} vues · ${nom(e, v.compte)}" to v.titre
        }
        for (v in e.aTraiter) if (v.etape == "a_verifier")
            m["relire:${v.id}"] = "👀 À relire · ${nom(e, v.compte)}" to v.titre
        for (a in e.alertes) {
            val t = a.optString("texte"); if (t.isBlank()) continue
            m["alerte:${a.optString("id")}:${t.hashCode()}"] = "⚠️ ${nom(e, a.optString("compte"))}" to t
        }
        return m
    }

    fun signaler(ctx: Context, e: Etat) {
        val prefs = ctx.getSharedPreferences("alertes", Context.MODE_PRIVATE)
        val vus = prefs.getStringSet("vus", null)
        val ev = evenements(e)
        if (vus != null && prefs.getBoolean("actif", true) && autorise(ctx)) {
            canal(ctx)
            val ouvrir = PendingIntent.getActivity(ctx, 0, Intent(ctx, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_IMMUTABLE)
            val nouveaux = ev.filterKeys { it !in vus }.entries.toList()
            // un palier de vues : seul le plus haut compte (pas 3 notifications d'un coup)
            val garder = nouveaux.filterNot { (k, _) ->
                k.startsWith("vues:") && nouveaux.any { (k2, _) ->
                    k2.startsWith("vues:") && k2.substringBeforeLast(':') == k.substringBeforeLast(':') &&
                        k2.substringAfterLast(':').toInt() > k.substringAfterLast(':').toInt() } }
            for ((k, tt) in garder.take(6)) {
                val n = NotificationCompat.Builder(ctx, CANAL)
                    .setSmallIcon(R.drawable.ic_lettre).setContentTitle(tt.first).setContentText(tt.second)
                    .setStyle(NotificationCompat.BigTextStyle().bigText(tt.second))
                    .setContentIntent(ouvrir).setAutoCancel(true).build()
                runCatching { NotificationManagerCompat.from(ctx).notify(k.hashCode(), n) }
            }
        }
        // on garde aussi les anciennes clés (une vidéo qui sort de la liste puis revient ne re-sonne pas)
        val tout = ((vus ?: emptySet()) + ev.keys).toList().takeLast(2000).toSet()
        prefs.edit().putStringSet("vus", tout).apply()
    }

    fun autorise(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
        ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    fun actif(ctx: Context) = ctx.getSharedPreferences("alertes", Context.MODE_PRIVATE).getBoolean("actif", true)
    fun definirActif(ctx: Context, oui: Boolean) =
        ctx.getSharedPreferences("alertes", Context.MODE_PRIVATE).edit().putBoolean("actif", oui).apply()
}
