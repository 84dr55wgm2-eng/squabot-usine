package fr.squabot.app

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody

/** Lit l'état de l'usine publié CHIFFRÉ (branche « etat » de squabot-usine) : aucun compte GitHub nécessaire,
 *  seulement le code de l'appli (donné dans la conversation avec Claude). AES-256-GCM, clé PBKDF2-SHA256. */
object Depot {
    private const val URL_ETAT = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/etat/etat.chiffre"
    const val URL_FICHIER = "https://api.github.com/repos/84dr55wgm2-eng/squabot/contents/"
    /** Miniatures, vignettes et photos de profil publiées à côté de l'état (images non sensibles). */
    const val URL_MEDIAS = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/etat/"
    const val URL_VERSION = "https://github.com/84dr55wgm2-eng/squabot-usine/releases/download/android/version.txt"
    const val URL_APK = "https://github.com/84dr55wgm2-eng/squabot-usine/releases/download/android/Squabot.apk"
    /** 17/12 : médias publics chiffrés sous des noms opaques ; la table chemin → nom voyage dans l'état chiffré.
     *  État ancien sans table : adresse directe (le temps que l'état suivant arrive). */
    @Volatile var tableMedias: Map<String, String> = emptyMap()
    @Volatile var codeMedias: String? = null
    fun media(chemin: String?): String? = chemin?.let { c ->
        if (tableMedias.isEmpty()) URL_MEDIAS + c else tableMedias[c]?.let { URL_MEDIAS + it } }

    private var cleMemo: Pair<String, ByteArray>? = null
    private fun cleOctets(code: String): ByteArray = cleMemo?.takeIf { it.first == code }?.second
        ?: javax.crypto.SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
            .generateSecret(javax.crypto.spec.PBEKeySpec(code.toCharArray(), "squabot-etat-v1".toByteArray(), 120_000, 256))
            .encoded.also { cleMemo = code to it }

    fun dechiffrerOctets(brut: ByteArray, code: String): ByteArray {
        val c = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        c.init(javax.crypto.Cipher.DECRYPT_MODE, javax.crypto.spec.SecretKeySpec(cleOctets(code), "AES"),
            javax.crypto.spec.GCMParameterSpec(128, brut, 0, 12))
        return c.doFinal(brut, 12, brut.size - 12)
    }

    /** Chargeur d'images qui déchiffre les médias « .bin » à la volée (Coil passe par OkHttp). */
    @Volatile private var chargeurMemo: coil.ImageLoader? = null
    fun chargeur(ctx: Context): coil.ImageLoader = chargeurMemo ?: coil.ImageLoader.Builder(ctx.applicationContext)
        .okHttpClient {
            okhttp3.OkHttpClient.Builder().addInterceptor { ch ->
                val r = ch.proceed(ch.request())
                val code = codeMedias
                if (!r.isSuccessful || code == null || !ch.request().url.encodedPath.endsWith(".bin")) r
                else {
                    val clair = dechiffrerOctets(r.body!!.bytes(), code)
                    r.newBuilder().body(clair.toResponseBody("image/jpeg".toMediaType())).build()
                }
            }.build()
        }.build().also { chargeurMemo = it }

    /** Dernière version publiée de l'appli (numéro), ou null. */
    fun derniereVersion(): Long? = runCatching {
        val c = URL(URL_VERSION).openConnection() as HttpURLConnection
        c.instanceFollowRedirects = true; c.connectTimeout = 10000; c.readTimeout = 10000
        if (c.responseCode != 200) null else c.inputStream.bufferedReader().readText().trim().toLong()
    }.getOrNull()
    private const val PREFS = "squabot"

    fun cle(ctx: Context): String? = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("cle", null)?.takeIf { it.isNotBlank() }
    fun definirCle(ctx: Context, cle: String) =
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("cle", cle.trim().uppercase().replace(" ", "").replace("\n", "")).apply()

    private fun cache(ctx: Context) = File(ctx.filesDir, "etat.json")

    /** Dernier état connu (sans réseau), ou null. */
    fun local(ctx: Context): Etat? = runCatching { codeMedias = cle(ctx); Etat(JSONObject(cache(ctx).readText())) }.getOrNull()

    fun dechiffrer(b64: String, code: String): String {
        val brut = android.util.Base64.decode(b64.trim(), android.util.Base64.DEFAULT)
        val spec = javax.crypto.spec.PBEKeySpec(code.toCharArray(), "squabot-etat-v1".toByteArray(), 120_000, 256)
        val cle = javax.crypto.SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).encoded
        val c = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        c.init(javax.crypto.Cipher.DECRYPT_MODE, javax.crypto.spec.SecretKeySpec(cle, "AES"),
            javax.crypto.spec.GCMParameterSpec(128, brut, 0, 12))
        return String(c.doFinal(brut, 12, brut.size - 12), Charsets.UTF_8)
    }

    /** Bouton Valider / Rejeter : envoyé au réveil Cloudflare, qui vérifie le code et lance decision.yml. */
    fun decider(ctx: Context, url: String, id: String, action: String, avis: String = ""): Result<String> = runCatching {
        val code = cle(ctx) ?: error("Code manquant")
        val c = URL(url.trimEnd('/') + "/decision").openConnection() as HttpURLConnection
        c.requestMethod = "POST"; c.doOutput = true; c.connectTimeout = 15000; c.readTimeout = 20000
        c.setRequestProperty("Content-Type", "application/json")
        c.outputStream.use { it.write(JSONObject().put("code", code).put("id", id).put("action", action).put("avis", avis).toString().toByteArray()) }
        val r = c.responseCode
        if (r != 200) error(if (r == 401) "Code refusé" else "Erreur $r")
        "OK"
    }

    /** Télécharge l'état ; garde la copie locale si le réseau échoue. */
    fun rafraichir(ctx: Context): Result<Etat> = runCatching {
        val code = cle(ctx) ?: error("Code manquant")
        codeMedias = code
        val c = URL(URL_ETAT + "?t=" + System.currentTimeMillis() / 30000).openConnection() as HttpURLConnection
        c.useCaches = false; c.setRequestProperty("Cache-Control", "no-cache")
        c.connectTimeout = 15000; c.readTimeout = 20000
        if (c.responseCode != 200) error("Serveur : ${c.responseCode}")
        val chiffre = c.inputStream.bufferedReader().readText()
        val txt = runCatching { dechiffrer(chiffre, code) }.getOrElse { error("Code refusé (401) : vérifie le code de l'appli") }
        val e = Etat(JSONObject(txt))
        cache(ctx).writeText(txt)
        runCatching { Alertes.signaler(ctx, e) }
        e
    }
}

/** Vue typée de data/etat.json (écrit par `python -m squabot etat`). Rien n'est codé en dur : une nouvelle chaîne
 *  apparaît partout dès qu'elle est dans l'état. */
class Etat(val j: JSONObject) {
    init {
        Depot.tableMedias = j.optJSONObject("medias")?.let { m -> m.keys().asSequence().associateWith { m.optString(it) } } ?: emptyMap()
    }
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
    val tendances: List<Tendance> get() = liste("tendances").map { Tendance(it) }
    val alertes: List<JSONObject> get() = liste("alertes")
    val revenus: Pair<Double, Double> get() = j.optJSONArray("revenus")?.let { it.optDouble(0) to it.optDouble(1) } ?: (0.0 to 0.0)
    val decisionUrl: String? get() = j.optString("decision_url").ifBlank { null }
    val devise: String get() = j.optString("devise", "$ CA")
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
    val image: String? get() = Depot.media(j.optString("image").ifBlank { null })
        ?: youtubeId?.let { "https://i.ytimg.com/vi/$it/hqdefault.jpg" }
    val vues: Int? get() = if (j.isNull("vues")) null else j.optInt("vues")
    val likes: Int? get() = if (j.isNull("likes")) null else j.optInt("likes")
    val aRelire: Boolean get() = j.optBoolean("a_relire")
    val planche: String? get() = Depot.media(j.optString("planche").ifBlank { null })
    val regardePct: Double? get() = if (j.isNull("regarde_pct")) null else j.optDouble("regarde_pct")
    val dureeVue: Double? get() = if (j.isNull("duree_vue_s")) null else j.optDouble("duree_vue_s")
}

class Chaine(val j: JSONObject) {
    val id: String get() = j.optString("id")
    val nom: String get() = j.optString("nom")
    val handle: String get() = j.optString("handle")
    val avatar: String? get() = Depot.media("a/" + j.optString("id") + ".jpg")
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
    val image: String? get() = Depot.media(j.optString("image").ifBlank { null })
    val date: String get() = j.optString("date")
}

class Tendance(val j: JSONObject) {
    val sujet: String get() = j.optString("sujet").replaceFirstChar { it.uppercase() }
    val score: Double get() = j.optDouble("score")
    val plateformes: List<String> get() = j.optJSONArray("plateformes")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
    val exemples: List<String> get() = j.optJSONArray("exemples")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
}
