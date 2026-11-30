package fr.squabot.app

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.*
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.appwidget.updateAll
import coil.compose.AsyncImage
import coil.request.ImageRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.cos
import kotlin.math.sin

private val Fond = Color(0xFF07070C)
private val Verre = Color(0x1FFFFFFF)
private val Bord = Color(0x22FFFFFF)
private val Doux = Color(0xFFA1A1AA)
private val Rose = Color(0xFFFF375F)
private val Orange = Color(0xFFFF9F0A)
private val Violet = Color(0xFF5E5CE6)
private val Vert = Color(0xFF30D158)
private val Cyan = Color(0xFF64D2FF)
private val Jaune = Color(0xFFFFD60A)

enum class Section(val titre: String, val icone: ImageVector) {
    Accueil("Accueil", Icons.Rounded.Home),
    APoster("À poster", Icons.Rounded.Schedule),
    ATraiter("À traiter", Icons.Rounded.Build),
    Sujets("Sujets", Icons.Rounded.Whatshot),
    Tendances("Tendances", Icons.Rounded.TrendingUp),
    Chaines("Chaînes", Icons.Rounded.Subscriptions),
    Reglages("Réglages", Icons.Rounded.Settings),
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Rafraichir.planifier(this)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Rose, background = Fond, surface = Color(0xFF15151C))) {
                Box(Modifier.fillMaxSize().background(Fond)) { FondAnime(); Appli() }
            }
        }
    }
}

/** Fond vivant : grandes taches de couleur floues qui dérivent lentement (verre liquide). */
@Composable
private fun FondAnime() {
    val t by rememberInfiniteTransition(label = "fond").animateFloat(0f, 6.2832f,
        infiniteRepeatable(tween(26000, easing = LinearEasing)), label = "t")
    Canvas(Modifier.fillMaxSize()) {
        val w = size.width; val h = size.height
        listOf(Triple(Rose, 0.0f, 0.55f), Triple(Violet, 2.1f, 0.6f), Triple(Orange, 4.2f, 0.45f), Triple(Cyan, 1.0f, 0.35f)).forEach { (c, ph, r) ->
            val cx = w * (0.5f + 0.38f * cos(t + ph)); val cy = h * (0.45f + 0.35f * sin(t * 0.8f + ph))
            drawCircle(Brush.radialGradient(listOf(c.copy(alpha = 0.22f), Color.Transparent), Offset(cx, cy), w * r), w * r, Offset(cx, cy))
        }
        drawRect(Color(0x66000000))
    }
}

@Composable
private fun Logo(taille: Int = 40) {
    val ang by rememberInfiniteTransition(label = "logo").animateFloat(0f, 1f, infiniteRepeatable(tween(6000, easing = LinearEasing), RepeatMode.Reverse), label = "a")
    Box(Modifier.size(taille.dp).clip(RoundedCornerShape((taille / 4).dp))
        .background(Brush.linearGradient(listOf(Orange, Rose, Violet), Offset(0f, 0f), Offset(200f * (0.5f + ang), 200f))),
        contentAlignment = Alignment.Center) {
        Text("S", color = Color.White, fontSize = (taille * 0.55).sp, fontWeight = FontWeight.Black)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Appli() {
    val ctx = LocalContext.current
    val portee = rememberCoroutineScope()
    var cle by remember { mutableStateOf(Depot.cle(ctx)) }
    var etat by remember { mutableStateOf(Depot.local(ctx)) }
    var erreur by remember { mutableStateOf<String?>(null) }
    var charge by remember { mutableStateOf(false) }
    var section by remember { mutableStateOf(Section.Accueil) }
    suspend fun recharger() {
        charge = true
        val r = withContext(Dispatchers.IO) { Depot.rafraichir(ctx) }
        r.onSuccess { etat = it; erreur = null; WidgetDirect().updateAll(ctx); WidgetChaines().updateAll(ctx) }.onFailure { erreur = it.message }
        charge = false
    }
    // « à la seconde » : tant que l'appli est ouverte, l'état est relu toutes les 30 s
    LaunchedEffect(cle) { if (cle != null) while (true) { recharger(); delay(30_000) } }

    if (cle == null) { Bienvenue { Depot.definirCle(ctx, it); cle = it }; return }
    val large = LocalConfiguration.current.screenWidthDp >= 600
    val e = etat
    val contenu: @Composable (PaddingValues) -> Unit = { pad ->
        PullToRefreshBox(isRefreshing = charge, onRefresh = { portee.launch { recharger() } }, modifier = Modifier.fillMaxSize().padding(pad)) {
            AnimatedContent(section, transitionSpec = { fadeIn(tween(220)) togetherWith fadeOut(tween(160)) }, label = "section") { s ->
                if (s == Section.Reglages) Reglages(e) { Depot.definirCle(ctx, ""); cle = null }
                else if (e == null || erreur?.contains("401") == true || erreur?.contains("403") == true || erreur?.contains("404") == true) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            val refus = erreur?.let { it.contains("401") || it.contains("403") || it.contains("404") } == true
                            Text(if (refus) "Code refusé : recopie le code de l'appli donné par Claude." else erreur ?: "Chargement…",
                                color = if (refus) Color.White else Doux, fontSize = 16.sp)
                            if (refus) {
                                Spacer(Modifier.height(16.dp))
                                Button(onClick = { Depot.definirCle(ctx, ""); cle = null }) { Text("Changer le code") }
                            }
                        }
                    }
                }
                else when (s) {
                    Section.Accueil -> Accueil(e, erreur) { section = it }
                    Section.APoster -> ListeVideos("À poster", e.aPoster + e.aVenir.filter { v -> e.aPoster.none { it.id == v.id } }, e)
                    Section.ATraiter -> ListeVideos("À traiter", e.aTraiter, e, vide = "Rien en attente : l'usine est à jour.")
                    Section.Sujets -> Sujets(e)
                    Section.Tendances -> Tendances(e)
                    Section.Chaines -> Chaines(e)
                    Section.Reglages -> Unit
                }
            }
        }
    }
    if (large) {
        Row(Modifier.fillMaxSize()) {
            NavigationRail(containerColor = Color(0x99101016), header = { Logo(44); Spacer(Modifier.height(8.dp)) }) {
                Section.entries.forEach { s ->
                    NavigationRailItem(selected = s == section, onClick = { section = s }, icon = { Icon(s.icone, null) },
                        label = { Text(s.titre, fontSize = 11.sp) })
                }
            }
            Box(Modifier.weight(1f).fillMaxHeight()) { contenu(PaddingValues(top = 24.dp)) }
        }
    } else {
        val bas = listOf(Section.Accueil, Section.APoster, Section.Sujets, Section.Chaines, Section.Reglages)
        Scaffold(containerColor = Color.Transparent, bottomBar = {
            NavigationBar(containerColor = Color(0xCC101016)) {
                bas.forEach { s -> NavigationBarItem(selected = s == section, onClick = { section = s }, icon = { Icon(s.icone, null) }, label = { Text(s.titre, fontSize = 10.sp) }) }
            }
        }) { contenu(it) }
    }
}

// ---------------------------------------------------------------- briques

@Composable
private fun Carte(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.clip(RoundedCornerShape(24.dp)).background(Verre).border(1.dp, Bord, RoundedCornerShape(24.dp))
        .then(if (onClick != null) Modifier.clickable { onClick() } else Modifier).padding(18.dp), content = contenu)
}

@Composable
private fun EnTete(titre: String, action: String? = null, onAction: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().padding(top = 18.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(titre, color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
        if (action != null && onAction != null) Text(action, color = Rose, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.clickable { onAction() })
    }
}

@Composable
private fun Avatar(c: Chaine?, taille: Int = 36) {
    Box(Modifier.size(taille.dp).clip(CircleShape).background(Color(c?.couleur ?: 0xFF333333)), contentAlignment = Alignment.Center) {
        if (c?.avatar != null) AsyncImage(c.avatar, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Text((c?.nom ?: "?").take(1), color = Color.White, fontWeight = FontWeight.Bold)
    }
}

private fun euros(p: Pair<Double, Double>) = if (p.second <= 0.0) "0 €" else if (p.first == p.second) "%.2f €".format(p.first) else "%.2f – %.2f €".format(p.first, p.second)

@Composable
private fun CarteVideo(v: Video, e: Etat, large: Boolean = false) {
    val ctx = LocalContext.current
    val c = e.chaine(v.compte)
    Column(Modifier.width(if (large) 320.dp else 240.dp).clip(RoundedCornerShape(18.dp)).background(Verre)
        .clickable(enabled = v.youtubeId != null) { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://youtu.be/${v.youtubeId}"))) }) {
        Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(Color(0x22000000))) {
            v.miniature?.let { AsyncImage(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
            Text(libelle(v.etape), color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold,
                modifier = Modifier.padding(8.dp).clip(RoundedCornerShape(8.dp)).background(couleurEtape(v.etape)).padding(horizontal = 8.dp, vertical = 3.dp))
        }
        Row(Modifier.padding(10.dp), verticalAlignment = Alignment.Top) {
            Avatar(c, 28); Spacer(Modifier.width(8.dp))
            Column {
                Text(v.titre, color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(buildString {
                    append(c?.nom ?: v.compte); if (v.quand.isNotBlank()) append(" · " + Temps.heure(v.quand))
                    v.vues?.let { append(" · ${nombre(it)} vues") }
                }, color = Doux, fontSize = 12.sp, maxLines = 1)
            }
        }
    }
}

private fun libelle(e: String) = when (e) { "publiee" -> "EN LIGNE"; "programmee" -> "PROGRAMMÉE"; "prete" -> "PRÊTE"; "fabrication" -> "EN FABRICATION"; "a_verifier" -> "À VÉRIFIER"; else -> e.uppercase() }
private fun couleurEtape(e: String) = when (e) { "publiee" -> Vert; "programmee" -> Color(0xFFB8860B); "prete" -> Violet; "fabrication" -> Color(0xFF0A84FF); else -> Orange }

// ---------------------------------------------------------------- sections

@Composable
private fun Accueil(e: Etat, erreur: String?, aller: (Section) -> Unit) {
    val large = LocalConfiguration.current.screenWidthDp >= 600
    LazyColumn(contentPadding = PaddingValues(horizontal = 20.dp, vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Logo(48); Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text("Squabot", fontSize = 32.sp, fontWeight = FontWeight.Black, color = Color.White)
                    Text("À jour : ${Temps.heure(e.maj)} · publication ${if (e.publication == "auto") "automatique" else "en pause"}", color = Doux, fontSize = 13.sp)
                }
            }
            erreur?.let { Text(it, color = Color(0xFFFF453A), fontSize = 13.sp) }
        }
        item {
            val cartes: @Composable (Modifier) -> Unit = { m ->
                Carte(m) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Payments, null, tint = Vert, modifier = Modifier.size(34.dp)); Spacer(Modifier.width(12.dp))
                        Column { Text("Revenus estimés · 30 j", color = Doux, fontSize = 12.sp); Text(euros(e.revenus), color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold) }
                    }
                    Spacer(Modifier.height(10.dp))
                    e.chaines.forEach { c -> Row(Modifier.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        Avatar(c, 26); Spacer(Modifier.width(10.dp)); Text(c.nom, color = Color.White, fontSize = 14.sp, modifier = Modifier.weight(1f)); Text(euros(c.revenus), color = Vert, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) } }
                }
            }
            val vues: @Composable (Modifier) -> Unit = { m ->
                Carte(m) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Visibility, null, tint = Cyan, modifier = Modifier.size(34.dp)); Spacer(Modifier.width(12.dp))
                        Column { Text("Vues · abonnés", color = Doux, fontSize = 12.sp); Text("${nombre(e.vues.toInt())} · ${nombre(e.abonnes.toInt())}", color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold) }
                    }
                    Spacer(Modifier.height(10.dp))
                    e.chaines.forEach { c -> Row(Modifier.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        Avatar(c, 26); Spacer(Modifier.width(10.dp)); Text(c.nom, color = Color.White, fontSize = 14.sp, modifier = Modifier.weight(1f)); Text("${nombre(c.vues)} vues", color = Cyan, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) } }
                }
            }
            if (large) Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) { cartes(Modifier.weight(1f)); vues(Modifier.weight(1f)) }
            else Column(verticalArrangement = Arrangement.spacedBy(14.dp)) { cartes(Modifier.fillMaxWidth()); vues(Modifier.fillMaxWidth()) }
        }
        item {
            EnTete("L'usine")
            val u = e.usine
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(Triple("En fabrication", u["fabrication"] ?: 0, Section.ATraiter) to Color(0xFF0A84FF),
                       Triple("À vérifier", u["a_verifier"] ?: 0, Section.ATraiter) to Orange,
                       Triple("Prêtes", u["prete"] ?: 0, Section.APoster) to Violet,
                       Triple("Programmées", u["programmee"] ?: 0, Section.APoster) to Jaune,
                       Triple("En ligne", u["publiee"] ?: 0, Section.Chaines) to Vert).forEach { (t, coul) ->
                    Column(Modifier.weight(1f).clip(RoundedCornerShape(18.dp)).background(Verre).clickable { aller(t.third) }.padding(vertical = 12.dp, horizontal = 8.dp),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(t.second.toString(), color = coul, fontSize = 24.sp, fontWeight = FontWeight.Bold)
                        Text(t.first, color = Doux, fontSize = 11.sp, maxLines = 1)
                    }
                }
            }
        }
        e.prochaine?.let { p -> item {
            Carte(onClick = { aller(Section.APoster) }) {
                Text("PROCHAINE PUBLICATION · ${Temps.dans(p.quand).uppercase()}", color = Jaune, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(6.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    p.miniature?.let { AsyncImage(it, null, Modifier.size(120.dp, 68.dp).clip(RoundedCornerShape(12.dp)), contentScale = ContentScale.Crop); Spacer(Modifier.width(12.dp)) }
                    Column { Text(p.titre, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 2); Text("${e.chaine(p.compte)?.nom ?: p.compte} · ${Temps.heure(p.quand)}", color = Doux, fontSize = 13.sp) }
                }
            }
        } }
        if (e.dernieres.isNotEmpty()) item {
            EnTete("En ligne", "Voir tout") { aller(Section.Chaines) }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(e.dernieres.take(10)) { CarteVideo(it, e) } }
        }
        if (e.sujets.isNotEmpty()) item {
            EnTete("Sujets en vue", "Voir plus") { aller(Section.Sujets) }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(e.sujets.take(10)) { CarteSujet(it, e) } }
        }
        if (e.alertes.isNotEmpty()) item {
            EnTete("À surveiller")
            Carte { e.alertes.forEach { a -> Text("• ${e.chaine(a.optString("compte"))?.nom ?: a.optString("compte")} : ${a.optString("texte")}", color = Orange, fontSize = 14.sp, modifier = Modifier.padding(vertical = 3.dp)) } }
        }
    }
}

@Composable
private fun ListeVideos(titre: String, liste: List<Video>, e: Etat, vide: String = "Rien pour l'instant.") {
    LazyVerticalGrid(GridCells.Adaptive(250.dp), contentPadding = PaddingValues(20.dp), horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { EnTete(titre) }
        if (liste.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { Text(vide, color = Doux) }
        items(liste) { CarteVideo(it, e) }
    }
}

@Composable
private fun CarteSujet(s: Sujet, e: Etat) {
    val ctx = LocalContext.current
    val cle = Depot.cle(ctx)
    Column(Modifier.width(220.dp).clip(RoundedCornerShape(18.dp)).background(Verre).clickable { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(s.url))) }) {
        Box(Modifier.fillMaxWidth().height(140.dp).background(Color(0x22000000))) {
            s.vignette?.takeIf { false }?.let { chemin ->   // vignettes du dépôt privé : plus lisibles sans compte GitHub
                val req = ImageRequest.Builder(ctx).data(Depot.URL_FICHIER + chemin).addHeader("Authorization", "Bearer $cle")
                    .addHeader("Accept", "application/vnd.github.raw+json").build()
                AsyncImage(req, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            }
            Row(Modifier.align(Alignment.BottomStart).padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(e.chaine(s.chaine), 20); Spacer(Modifier.width(6.dp))
                Text("♥ ${nombre(s.likes)} · ${nombre(s.vues)} vues", color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(Color(0xAA000000)).padding(horizontal = 6.dp, vertical = 2.dp))
            }
        }
        Column(Modifier.padding(10.dp)) {
            Text("@${s.auteur}", color = Doux, fontSize = 11.sp)
            Text(s.texte, color = Color.White, fontSize = 13.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun Sujets(e: Etat) {
    LazyColumn(contentPadding = PaddingValues(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item { EnTete("Sujets en vue sur 𝕏") }
        e.chaines.forEach { c ->
            val l = e.sujets.filter { it.chaine == c.id }
            if (l.isNotEmpty()) item {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 10.dp, bottom = 6.dp)) { Avatar(c, 24); Spacer(Modifier.width(8.dp)); Text(c.nom, color = Color.White, fontWeight = FontWeight.SemiBold) }
                LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(l) { CarteSujet(it, e) } }
            }
        }
        if (e.sujets.isEmpty()) item { Text("La veille 𝕏 n'a pas encore retenu de sujet.", color = Doux) }
    }
}

@Composable
private fun Tendances(e: Etat) {
    LazyColumn(contentPadding = PaddingValues(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { EnTete("Tendances du moment") }
        items(e.tendances) { t ->
            Carte {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(t.optString("sujet").replaceFirstChar { it.uppercase() }, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    Text("%.0f".format(t.optDouble("score")), color = Rose, fontWeight = FontWeight.Bold)
                }
                val pf = t.optJSONArray("plateformes"); val l = (0 until (pf?.length() ?: 0)).map { pf!!.optString(it) }
                Text(l.joinToString(" · "), color = Doux, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun Chaines(e: Etat) {
    LazyVerticalGrid(GridCells.Adaptive(320.dp), contentPadding = PaddingValues(20.dp), horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { EnTete("Mes chaînes") }
        items(e.chaines) { c ->
            Carte {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Avatar(c, 52); Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) { Text(c.nom, color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold); Text(c.handle, color = Doux, fontSize = 12.sp) }
                }
                Spacer(Modifier.height(12.dp))
                Row { listOf("abonnés" to nombre(c.abonnes), "vues" to nombre(c.vues), "revenus" to euros(c.revenus)).forEach { (l, v) ->
                    Column(Modifier.weight(1f)) { Text(v, color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold); Text(l, color = Doux, fontSize = 11.sp) } } }
                Spacer(Modifier.height(10.dp))
                // objectif monétisation YouTube : 1 000 abonnés
                val ab = (c.abonnes ?: 0).coerceAtMost(1000)
                Text("Objectif monétisation · ${nombre(c.abonnes ?: 0)} / 1 000 abonnés", color = Doux, fontSize = 12.sp)
                LinearProgressIndicator(progress = { ab / 1000f }, color = Color(c.couleur), trackColor = Color(0x22FFFFFF), modifier = Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(4.dp)))
                Spacer(Modifier.height(8.dp))
                Text("${c.publiees} en ligne · ${c.aVenir} programmée(s)", color = Doux, fontSize = 12.sp)
            }
        }
        val enLigne = e.dernieres
        if (enLigne.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) { EnTete("Vidéos en ligne") }
            items(enLigne) { CarteVideo(it, e) }
        }
    }
}

@Composable
private fun Reglages(e: Etat?, oublierCle: () -> Unit) {
    LazyColumn(contentPadding = PaddingValues(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { EnTete("Réglages") }
        item { Carte {
            Text("Publication", color = Doux, fontSize = 12.sp)
            Text(if (e?.publication == "auto") "Automatique : les vidéos partent seules à leur créneau" else "En pause : rien ne part tant qu'elle n'est pas réactivée", color = Color.White, fontSize = 15.sp)
        } }
        item { Carte {
            Text("Mise à jour", color = Doux, fontSize = 12.sp)
            Text("Toutes les 30 s quand l'appli est ouverte, toutes les 30 min pour les widgets. Tirer vers le bas pour actualiser.", color = Color.White, fontSize = 15.sp)
            Text("Dernier état : ${e?.maj ?: "aucun (clé refusée ?)"}", color = Doux, fontSize = 12.sp)
        } }
        item { Carte(onClick = oublierCle) { Text("Changer le code de l'appli", color = Rose, fontSize = 15.sp, fontWeight = FontWeight.SemiBold) } }
    }
}

@Composable
private fun Bienvenue(valider: (String) -> Unit) {
    var t by remember { mutableStateOf("") }
    Box(Modifier.fillMaxSize().safeDrawingPadding().padding(24.dp), contentAlignment = Alignment.Center) {
    Column(Modifier.widthIn(max = 560.dp).fillMaxWidth(), verticalArrangement = Arrangement.Center) {
        Logo(64); Spacer(Modifier.height(16.dp))
        Text("Squabot", fontSize = 40.sp, fontWeight = FontWeight.Black, color = Color.White)
        Spacer(Modifier.height(8.dp))
        Text("Colle le code de l'appli Squabot (Claude te le donne dans la conversation). Il reste sur cet appareil.", color = Doux)
        Text("Version " + runCatching { LocalContext.current.packageManager.getPackageInfo(LocalContext.current.packageName, 0).versionName }.getOrDefault("?") + " · connexion par code", color = Doux, fontSize = 12.sp)
        Spacer(Modifier.height(20.dp))
        OutlinedTextField(t, { t = it }, label = { Text("Code de l'appli") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(16.dp))
        Button(onClick = { valider(t.trim()) }, enabled = t.trim().length >= 10, modifier = Modifier.fillMaxWidth()) { Text("Continuer") }
    }
    }
}
