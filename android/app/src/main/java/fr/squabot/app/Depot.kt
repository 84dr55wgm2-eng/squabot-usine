package fr.squabot.app

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** Lit data/etat.json dans le dépôt privé des données (clé GitHub en lecture seule rangée sur l'appareil). */
object Depot {
    private const val URL_ETAT = "https://api.github.com/repos/84dr55wgm2-eng/squabot/contents/data/etat.json"
    const val URL_FICHIER = "https://api.github.com/repos/84dr55wgm2-eng/squabot/contents/"
    private const val PREFS = "squabot"

    fun cle(ctx: Context): String? = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("cle", null)?.takeIf { it.isNotBlank() }
    fun definirCle(ctx: Context, cle: String) =
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("cle", cle.trim()).apply()

    private fun cache(ctx: Context) = File(ctx.filesDir, "etat.json")

    /** Dernier état connu (sans réseau), ou null. */
    fun local(ctx: Context): Etat? = runCatching { Etat(JSONObject(cache(ctx).readText())) }.getOrNull()

    /** Télécharge l'état ; garde la copie locale si le réseau échoue. */
    fun rafraichir(ctx: Context): Result<Etat> = runCatching {
        val cle = cle(ctx) ?: error("Clé GitHub manquante")
        val c = URL(URL_ETAT).openConnection() as HttpURLConnection
        c.setRequestProperty("Authorization", "Bearer $cle")
        c.setRequestProperty("Accept", "application/vnd.github.raw+json")
        c.setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
        c.useCaches = false; c.setRequestProperty("Cache-Control", "no-cache")
        c.connectTimeout = 15000; c.readTimeout = 20000
        if (c.responseCode != 200) error("GitHub répond ${c.responseCode}")
        val txt = c.inputStream.bufferedReader().readText()
        val e = Etat(JSONObject(txt))
        cache(ctx).writeText(txt)
        e
    }
}

/** Vue typée de data/etat.json (écrit par `python -m squabot etat`). Rien n'est codé en dur : une nouvelle chaîne
 *  apparaît partout dès qu'elle est dans l'état. */
class Etat(val j: JSONObject) {
    val maj: String get() = j.optString("maj")
    val publication: String get() = j.optString("publication", "manuel")
    val prochaine: Video? get() = j.optJSONObject("prochaine")?.let { Video(it) }
    val usine: Map<String, Int> get() = j.optJSONObject("usine")?.let { u -> u.keys().asSequence().associateWith { u.optInt(it) } } ?: emptyMap()
    val chaines: List<Chaine> get() = liste("chaines").map { Chaine(it) }
    val aVenir: List<Video> get() = liste("a_venir").map { Video(it) }
    val dernieres: List<Video> get() = liste("dernieres").map { Video(it) }
    val aPoster: List<Video> get() = liste("a_poster").map { Video(it) }
    val aTraiter: List<Video> get() = liste("a_traiter").map { Video(it) }
    val sujets: List<Sujet> get() = liste("sujets").map { Sujet(it) }
    val tendances: List<JSONObject> get() = liste("tendances")
    val alertes: List<JSONObject> get() = liste("alertes")
    val revenus: Pair<Double, Double> get() = j.optJSONArray("revenus")?.let { it.optDouble(0) to it.optDouble(1) } ?: (0.0 to 0.0)
    val vues: Long get() = j.optLong("vues")
    val abonnes: Long get() = j.optLong("abonnes")
    fun chaine(id: String) = chaines.firstOrNull { it.id == id }
    private fun liste(k: String): List<JSONObject> {
        val a = j.optJSONArray(k) ?: return emptyList()
        return (0 until a.length()).mapNotNull { a.optJSONObject(it) }
    }
}

class Video(val j: JSONObject) {
    val id: String get() = j.optString("id")
    val titre: String get() = j.optString("titre")
    val compte: String get() = j.optString("compte")
    val quand: String get() = j.optString("quand")
    val etape: String get() = j.optString("etape")
    val youtubeId: String? get() = j.optString("youtube_id").ifBlank { null }
    val miniature: String? get() = j.optString("miniature").ifBlank { null }
    val vues: Int? get() = if (j.isNull("vues")) null else j.optInt("vues")
    val likes: Int? get() = if (j.isNull("likes")) null else j.optInt("likes")
}

class Chaine(val j: JSONObject) {
    val id: String get() = j.optString("id")
    val nom: String get() = j.optString("nom")
    val handle: String get() = j.optString("handle")
    val avatar: String? get() = j.optString("avatar").ifBlank { null }
    val couleur: Long get() = runCatching { ("FF" + j.optString("couleur").removePrefix("#")).toLong(16) }.getOrDefault(0xFFFF375F)
    val abonnes: Int? get() = if (j.isNull("abonnes")) null else j.optInt("abonnes")
    val vues: Int? get() = if (j.isNull("vues_total")) null else j.optInt("vues_total")
    val publiees: Int get() = j.optInt("publiees")
    val aVenir: Int get() = j.optInt("a_venir")
    val revenus: Pair<Double, Double> get() = j.optJSONArray("revenus")?.let { it.optDouble(0) to it.optDouble(1) } ?: (0.0 to 0.0)
}

class Sujet(val j: JSONObject) {
    val chaine: String get() = j.optString("chaine")
    val texte: String get() = j.optString("texte")
    val auteur: String get() = j.optString("auteur")
    val url: String get() = j.optString("url")
    val likes: Int get() = j.optInt("likes")
    val vues: Int get() = j.optInt("vues")
    val vignette: String? get() = j.optString("vignette").ifBlank { null }
}
