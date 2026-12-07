package fr.squabot.app

import java.time.Duration
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/** Les dates de l'usine sont à l'heure de Paris ; on les affiche à l'heure de l'appareil. */
object Temps {
    private val F = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")
    private val PARIS = ZoneId.of("Europe/Paris")

    fun local(paris: String): ZonedDateTime? = runCatching {
        LocalDateTime.parse(paris.take(16), F).atZone(PARIS).withZoneSameInstant(ZoneId.systemDefault())
    }.getOrNull()

    fun heure(paris: String): String = local(paris)?.format(DateTimeFormatter.ofPattern("EEE HH:mm")) ?: paris

    fun dans(paris: String): String {
        val t = local(paris) ?: return ""
        val d = Duration.between(ZonedDateTime.now(), t)
        if (d.isNegative) return "maintenant"
        val h = d.toHours(); val m = d.toMinutes() % 60
        return if (h >= 24) "dans ${h / 24} j ${h % 24} h" else if (h > 0) "dans $h h ${"%02d".format(m)}" else "dans $m min"
    }
}

fun nomChaine(id: String, e: Etat? = null) = e?.chaine(id)?.nom?.ifBlank { null } ?: id.replaceFirstChar { it.uppercase() }
fun nombre(n: Int?): String = when {
    n == null -> "—"
    n >= 1_000_000 -> "%.1f M".format(n / 1_000_000.0)
    n >= 10_000 -> "${n / 1000} k"
    n >= 1_000 -> "%.1f k".format(n / 1000.0)
    else -> n.toString()
}
