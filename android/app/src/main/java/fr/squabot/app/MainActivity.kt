package fr.squabot.app

import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.pm.PackageInfoCompat
import androidx.glance.appwidget.updateAll
import coil.compose.AsyncImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// Palette : surfaces pleines et nettes (rien de translucide derrière le texte), un seul accent.
private val Fond = Color(0xFF0E0E12)
private val Surface1 = Color(0xFF17171D)
private val Surface2 = Color(0xFF202028)
private val Bord = Color(0xFF2A2A34)
private val Texte = Color(0xFFF4F4F6)
private val Doux = Color(0xFF9B9BA8)
private val Rose = Color(0xFFFF3D5A)
private val Orange = Color(0xFFFF9F0A)
private val Violet = Color(0xFF7B79FF)
private val Vert = Color(0xFF34D399)
private val Cyan = Color(0xFF5AC8FA)
private val Jaune = Color(0xFFFFD60A)
private val Bleu = Color(0xFF0A84FF)

enum class Section(val titre: String, val icone: ImageVector) {
    Accueil("Accueil", Icons.Rounded.Home),
    APoster("À poster", Icons.Rounded.Schedule),
    ATraiter("À traiter", Icons.Rounded.Build),
    Sujets("Sujets", Icons.Rounded.Whatshot),
    Tendances("Tendances", Icons.Rounded.TrendingUp),
    Chaines("Chaînes", Icons.Rounded.Subscriptions),
    Reglages("Réglages", Icons.Rounded.Settings),
}

/** Ce qui est ouvert en fiche détaillée (une seule à la fois). */
sealed class Fiche {
    data class DeVideo(val v: Video) : Fiche()
    data class DeSujet(val s: Sujet) : Fiche()
    data class DeTendance(val t: Tendance) : Fiche()
    data class DeChaine(val c: Chaine) : Fiche()
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Rafraichir.planifier(this)
        Alertes.canal(this)
        if (android.os.Build.VERSION.SDK_INT >= 33 && !Alertes.autorise(this))
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Rose, background = Fond, surface = Surface1, onSurface = Texte)) {
                Box(Modifier.fillMaxSize().background(Fond)) { Lueur(); Appli() }
            }
        }
    }
}

/** Une lueur fixe en haut de l'écran : de la couleur sans flouter le contenu. */
@Composable
private fun Lueur() {
    Box(Modifier.fillMaxWidth().height(260.dp).background(
        Brush.verticalGradient(listOf(Rose.copy(alpha = 0.13f), Violet.copy(alpha = 0.06f), Color.Transparent))))
}

@Composable
private fun Logo(taille: Int = 40) {
    val ang by rememberInfiniteTransition(label = "logo").animateFloat(0f, 1f,
        infiniteRepeatable(tween(5000, easing = LinearEasing), RepeatMode.Reverse), label = "a")
    Box(Modifier.size(taille.dp).clip(RoundedCornerShape((taille / 4).dp))
        .background(Brush.linearGradient(listOf(Orange, Rose, Violet), Offset(0f, 0f), Offset(240f * (0.4f + ang), 200f))),
        contentAlignment = Alignment.Center) {
        Text("S", color = Color.White, fontSize = (taille * 0.55).sp, fontWeight = FontWeight.Black)
    }
}

private fun ouvrir(ctx: android.content.Context, url: String) =
    runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }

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
    var fiche by remember { mutableStateOf<Fiche?>(null) }
    var nouvelleVersion by remember { mutableStateOf(false) }
    val versionInstallee = remember {
        runCatching { PackageInfoCompat.getLongVersionCode(ctx.packageManager.getPackageInfo(ctx.packageName, 0)) }.getOrDefault(0L)
    }
    var majEnCours by remember { mutableStateOf<Float?>(null) }
    fun mettreAJour() {
        if (majEnCours != null) return
        majEnCours = 0f
        portee.launch {
            val r = withContext(Dispatchers.IO) { runCatching { MiseAJour.telecharger(ctx) { p -> majEnCours = p } } }
            majEnCours = null
            r.onSuccess { MiseAJour.installer(ctx, it) }.onFailure { erreur = "Mise à jour : ${it.message}" }
        }
    }
    suspend fun recharger() {
        charge = true
        val r = withContext(Dispatchers.IO) { Depot.rafraichir(ctx) }
        r.onSuccess { etat = it; erreur = null; runCatching { WidgetDirect().updateAll(ctx); WidgetChaines().updateAll(ctx) } }
            .onFailure { erreur = it.message }
        charge = false
    }
    // à jour « à la seconde » : relu toutes les 30 s tant que l'appli est ouverte
    LaunchedEffect(cle) { if (cle != null) while (true) { recharger(); delay(30_000) } }
    // nouvelle version de l'appli publiée ? (vérifié à l'ouverture puis toutes les heures)
    LaunchedEffect(Unit) {
        while (true) {
            val v = withContext(Dispatchers.IO) { Depot.derniereVersion() }
            nouvelleVersion = v != null && versionInstallee in 1 until v
            delay(3_600_000)
        }
    }

    if (cle == null) { Bienvenue { Depot.definirCle(ctx, it); cle = Depot.cle(ctx) }; return }
    val large = LocalConfiguration.current.screenWidthDp >= 600
    val e = etat
    val refuse = erreur?.contains("refusé") == true
    val contenu: @Composable (PaddingValues) -> Unit = { pad ->
        Column(Modifier.fillMaxSize().padding(pad)) {
            if (nouvelleVersion || majEnCours != null) Bandeau(
                majEnCours?.let { "Téléchargement de la mise à jour… ${(it * 100).toInt()} %" } ?: "Nouvelle version de l'appli disponible",
                if (majEnCours != null) "" else "Mettre à jour", Bleu) { mettreAJour() }
            if (erreur != null && e != null && !refuse) Bandeau("Hors ligne · dernières données de ${Temps.heure(e.maj)}", "Réessayer", Surface2) {
                portee.launch { recharger() }
            }
            PullToRefreshBox(isRefreshing = charge, onRefresh = { portee.launch { recharger() } }, modifier = Modifier.fillMaxSize()) {
                AnimatedContent(section, transitionSpec = { fadeIn(tween(180)) togetherWith fadeOut(tween(120)) }, label = "s") { s ->
                    when {
                        s == Section.Reglages -> Reglages(e, versionInstallee, { mettreAJour() }) { Depot.definirCle(ctx, ""); cle = null }
                        refuse || e == null -> Centre {
                            Text(if (refuse) "Code refusé : recopie le code de l'appli donné par Claude." else erreur ?: "Chargement…",
                                color = if (refuse) Texte else Doux, fontSize = 16.sp)
                            if (refuse) { Spacer(Modifier.height(16.dp)); Button(onClick = { Depot.definirCle(ctx, ""); cle = null }) { Text("Changer le code") } }
                        }
                        else -> {
                            val ouvrirFiche: (Fiche) -> Unit = { fiche = it }
                            when (s) {
                                Section.Accueil -> Accueil(e, { section = it }, ouvrirFiche)
                                Section.APoster -> Grille("À poster", e.aPoster + e.aVenir.filter { v -> e.aPoster.none { it.id == v.id } }, e, ouvrirFiche)
                                Section.ATraiter -> Grille("À traiter", e.aTraiter, e, ouvrirFiche, "Rien en attente : l'usine est à jour.")
                                Section.Sujets -> Sujets(e, ouvrirFiche)
                                Section.Tendances -> Tendances(e, ouvrirFiche)
                                Section.Chaines -> Chaines(e, ouvrirFiche)
                                else -> Unit
                            }
                        }
                    }
                }
            }
        }
    }
    if (large) {
        Row(Modifier.fillMaxSize().safeDrawingPadding()) {
            NavigationRail(containerColor = Surface1, header = { Logo(44); Spacer(Modifier.height(8.dp)) }) {
                Section.entries.forEach { s ->
                    NavigationRailItem(selected = s == section, onClick = { section = s }, icon = { Icon(s.icone, null) },
                        label = { Text(s.titre, fontSize = 11.sp) },
                        colors = NavigationRailItemDefaults.colors(indicatorColor = Rose.copy(alpha = 0.22f), selectedIconColor = Rose))
                }
            }
            Box(Modifier.weight(1f).fillMaxHeight()) { contenu(PaddingValues(top = 8.dp)) }
        }
    } else {
        val bas = listOf(Section.Accueil, Section.APoster, Section.Sujets, Section.Chaines, Section.Reglages)
        Scaffold(containerColor = Color.Transparent, bottomBar = {
            NavigationBar(containerColor = Surface1) {
                bas.forEach { s -> NavigationBarItem(selected = s == section, onClick = { section = s }, icon = { Icon(s.icone, null) },
                    label = { Text(s.titre, fontSize = 10.sp) },
                    colors = NavigationBarItemDefaults.colors(indicatorColor = Rose.copy(alpha = 0.22f), selectedIconColor = Rose)) }
            }
        }) { contenu(it) }
    }
    if (e != null) fiche?.let { f -> FicheDialogue(f, e, { fiche = it }) { fiche = null } }
}

// ---------------------------------------------------------------- briques

@Composable
private fun Centre(contenu: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(Modifier.padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, content = contenu)
    }
}

@Composable
private fun Bandeau(texte: String, action: String, couleur: Color, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 6.dp).clip(RoundedCornerShape(14.dp)).background(couleur)
        .padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(texte, color = Texte, fontSize = 14.sp, modifier = Modifier.weight(1f))
        Text(action, color = Texte, fontSize = 14.sp, fontWeight = FontWeight.Bold, modifier = Modifier.clickable { onClick() })
    }
}

@Composable
private fun Carte(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, contenu: @Composable ColumnScope.() -> Unit) {
    Column(modifier.clip(RoundedCornerShape(18.dp)).background(Surface1).border(1.dp, Bord, RoundedCornerShape(18.dp))
        .then(if (onClick != null) Modifier.clickable { onClick() } else Modifier).padding(18.dp), content = contenu)
}

@Composable
private fun EnTete(titre: String, action: String? = null, onAction: (() -> Unit)? = null) {
    Row(Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(titre, color = Texte, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
        if (action != null && onAction != null) Text(action, color = Rose, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable { onAction() }.padding(6.dp))
    }
}

@Composable
private fun Avatar(c: Chaine?, taille: Int = 36) {
    Box(Modifier.size(taille.dp).clip(CircleShape).background(Color(c?.couleur ?: 0xFF333333)), contentAlignment = Alignment.Center) {
        Text((c?.nom ?: "?").take(1), color = Color.White, fontWeight = FontWeight.Bold)
        c?.avatar?.let { AsyncImage(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
    }
}

@Composable
private fun Vignette(url: String?, modifier: Modifier, contenu: @Composable BoxScope.() -> Unit = {}) {
    Box(modifier.background(Surface2)) {
        if (url != null) AsyncImage(url, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Icon(Icons.Rounded.Movie, null, tint = Bord, modifier = Modifier.align(Alignment.Center).size(40.dp))
        contenu()
    }
}

@Composable
private fun Pastille(texte: String, couleur: Color, modifier: Modifier = Modifier) {
    Text(texte, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold, maxLines = 1,
        modifier = modifier.clip(RoundedCornerShape(8.dp)).background(couleur).padding(horizontal = 8.dp, vertical = 3.dp))
}

private fun argent(p: Pair<Double, Double>, devise: String) = when {
    p.second <= 0.0 -> "0 $devise"
    p.first == p.second -> "%.2f %s".format(p.first, devise)
    else -> "%.2f – %.2f %s".format(p.first, p.second, devise)
}

private fun libelle(e: String) = when (e) { "publiee" -> "EN LIGNE"; "programmee" -> "PROGRAMMÉE"; "prete" -> "PRÊTE"; "fabrication" -> "EN FABRICATION"; "a_verifier" -> "À VÉRIFIER"; else -> e.uppercase() }
private fun couleurEtape(e: String) = when (e) { "publiee" -> Vert; "programmee" -> Color(0xFFB8860B); "prete" -> Violet; "fabrication" -> Bleu; else -> Orange }

/** Carte vidéo de taille fixe : miniature 16:9 + titre sur 2 lignes réservées (toutes les cartes alignées). */
@Composable
private fun CarteVideo(v: Video, e: Etat, modifier: Modifier = Modifier, ouvrir: (Fiche) -> Unit) {
    val c = e.chaine(v.compte)
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(Surface1).border(1.dp, Bord, RoundedCornerShape(16.dp))
        .clickable { ouvrir(Fiche.DeVideo(v)) }) {
        Vignette(v.image, Modifier.fillMaxWidth().aspectRatio(16f / 9f)) {
            Pastille(libelle(v.etape), couleurEtape(v.etape), Modifier.padding(8.dp))
        }
        Row(Modifier.padding(10.dp).height(62.dp), verticalAlignment = Alignment.Top) {
            Avatar(c, 28); Spacer(Modifier.width(8.dp))
            Column {
                Text(v.titre, color = Texte, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(buildString {
                    append(c?.nom ?: v.compte); if (v.quand.isNotBlank()) append(" · " + Temps.heure(v.quand))
                    v.vues?.let { append(" · ${nombre(it)} vues") }
                }, color = Doux, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** Carte sujet de taille fixe : vignette + 3 lignes de texte réservées. */
@Composable
private fun CarteSujet(s: Sujet, e: Etat, modifier: Modifier = Modifier, ouvrir: (Fiche) -> Unit) {
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(Surface1).border(1.dp, Bord, RoundedCornerShape(16.dp))
        .clickable { ouvrir(Fiche.DeSujet(s)) }) {
        Vignette(s.image, Modifier.fillMaxWidth().aspectRatio(4f / 3f)) {
            Row(Modifier.align(Alignment.BottomStart).padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(e.chaine(s.chaine), 20); Spacer(Modifier.width(6.dp))
                Pastille("♥ ${nombre(s.likes)} · ${nombre(s.vues)} vues", Color(0xCC000000))
            }
        }
        Column(Modifier.padding(10.dp).height(78.dp)) {
            Text("@${s.auteur}", color = Doux, fontSize = 11.sp, maxLines = 1)
            Text(s.texte, color = Texte, fontSize = 13.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
        }
    }
}

// ---------------------------------------------------------------- fiches détaillées (centrées)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FicheDialogue(f: Fiche, e: Etat, changer: (Fiche) -> Unit, fermer: () -> Unit) {
    val ctx = LocalContext.current
    val conf = LocalConfiguration.current
    val largeur: Dp = minOf(conf.screenWidthDp.dp - 32.dp, 620.dp)
    Dialog(onDismissRequest = fermer, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.width(largeur).heightIn(max = (conf.screenHeightDp * 0.88f).dp)
            .clip(RoundedCornerShape(24.dp)).background(Surface1).border(1.dp, Bord, RoundedCornerShape(24.dp))
            .verticalScroll(rememberScrollState())) {
            when (f) {
                is Fiche.DeVideo -> {
                    val v = f.v; val c = e.chaine(v.compte)
                    Vignette(v.image, Modifier.fillMaxWidth().aspectRatio(16f / 9f)) { Pastille(libelle(v.etape), couleurEtape(v.etape), Modifier.padding(12.dp)) }
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(v.titre, color = Texte, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        Row(verticalAlignment = Alignment.CenterVertically) { Avatar(c, 28); Spacer(Modifier.width(8.dp)); Text(c?.nom ?: v.compte, color = Doux) }
                        if (v.quand.isNotBlank()) Info("Sortie", "${Temps.heure(v.quand)} (${Temps.dans(v.quand)})")
                        v.vues?.let { Info("Vues", nombre(it)) }
                        v.likes?.let { Info("J'aime", nombre(it)) }
                        if (v.aRelire) {
                            Text("À relire avant publication", color = Orange, fontWeight = FontWeight.SemiBold)
                            v.planche?.let { Vignette(it, Modifier.fillMaxWidth().aspectRatio(0.75f)) {} }
                        }
                        val url = e.decisionUrl
                        if (url != null && v.etape in listOf("prete", "programmee", "a_verifier")) {
                            val scope = rememberCoroutineScope()
                            var msg by remember { mutableStateOf<String?>(null) }
                            var confirmer by remember { mutableStateOf(false) }
                            fun envoyer(action: String) {
                                msg = "Envoi…"
                                scope.launch {
                                    val r = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Depot.decider(ctx, url, v.id, action) }
                                    msg = r.fold({ if (action == "valider") "Validée ✓ (prise en compte d'ici 2 min)" else "Rejetée ✓ (retirée du programme)" },
                                                 { "Échec : ${it.message}" })
                                }
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                if (v.aRelire) Button(onClick = { envoyer("valider") }) { Text("Valider") }
                                OutlinedButton(onClick = { if (confirmer) { confirmer = false; envoyer("rejeter") } else confirmer = true }) {
                                    Text(if (confirmer) "Confirmer le rejet" else "Rejeter", color = Rose)
                                }
                            }
                            msg?.let { Text(it, color = Doux, fontSize = 13.sp) }
                        }
                        if (url != null) {        // ta note : le bot la lit avant d'écrire les vidéos suivantes
                            val scope = rememberCoroutineScope()
                            var note by remember { mutableStateOf(0) }
                            var avis by remember { mutableStateOf("") }
                            var msgN by remember { mutableStateOf<String?>(null) }
                            Text("Ta note (le bot apprend avec)", fontWeight = FontWeight.SemiBold)
                            Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                                for (n in 1..10) Text("$n", modifier = Modifier.clickable { note = n }
                                    .background(if (n == note) Orange else Color(0x22FFFFFF), RoundedCornerShape(6.dp))
                                    .padding(horizontal = 7.dp, vertical = 6.dp), fontSize = 14.sp)
                            }
                            OutlinedTextField(value = avis, onValueChange = { avis = it.take(500) }, modifier = Modifier.fillMaxWidth(),
                                placeholder = { Text("Ce qui va / ce qui ne va pas (facultatif)") }, minLines = 2)
                            Button(enabled = note > 0, onClick = {
                                msgN = "Envoi…"
                                scope.launch {
                                    val r = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Depot.decider(ctx, url, v.id, "note-$note", avis) }
                                    msgN = r.fold({ "Note envoyée ✓" }, { "Échec : ${it.message}" })
                                }
                            }) { Text("Envoyer la note") }
                            msgN?.let { Text(it, color = Doux, fontSize = 13.sp) }
                        }
                        v.regardePct?.let { Info("Regardée", "${it.toInt()} % en moyenne" + (v.dureeVue?.let { d -> " (${d.toInt()} s)" } ?: "")) }
                        Actions {
                            v.youtubeId?.let { id -> Button(onClick = { ouvrir(ctx, "https://youtu.be/$id") }) { Text("Voir sur YouTube") } }
                            OutlinedButton(onClick = fermer) { Text("Fermer") }
                        }
                    }
                }
                is Fiche.DeSujet -> {
                    val s = f.s
                    if (s.image != null) Vignette(s.image, Modifier.fillMaxWidth().aspectRatio(4f / 3f))
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Avatar(e.chaine(s.chaine), 28); Spacer(Modifier.width(8.dp))
                            Text("Pour ${e.chaine(s.chaine)?.nom ?: s.chaine} · @${s.auteur}", color = Doux)
                        }
                        Text(s.texte, color = Texte, fontSize = 16.sp)
                        Info("Popularité", "♥ ${nombre(s.likes)} · ${nombre(s.vues)} vues")
                        if (s.date.isNotBlank()) Info("Posté", s.date.take(16))
                        Actions {
                            Button(onClick = { ouvrir(ctx, s.url) }) { Text("Ouvrir sur 𝕏") }
                            OutlinedButton(onClick = fermer) { Text("Fermer") }
                        }
                    }
                }
                is Fiche.DeTendance -> {
                    val t = f.t
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(t.sujet, color = Texte, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                        Info("Force de la tendance", "%.0f".format(t.score))
                        Text("Vue sur", color = Doux, fontSize = 13.sp)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            t.plateformes.forEach { Pastille(it, Surface2) }
                        }
                        if (t.exemples.isNotEmpty()) {
                            Text("Ce qui en parle", color = Doux, fontSize = 13.sp)
                            t.exemples.forEach { Text("• " + it.replaceFirstChar { c -> c.uppercase() }, color = Texte, fontSize = 15.sp) }
                        }
                        Actions {
                            Button(onClick = { ouvrir(ctx, "https://www.google.com/search?q=" + Uri.encode(t.sujet)) }) { Text("Chercher sur Google") }
                            OutlinedButton(onClick = { ouvrir(ctx, "https://news.google.com/search?q=" + Uri.encode(t.sujet) + "&hl=fr") }) { Text("Actualités") }
                        }
                    }
                }
                is Fiche.DeChaine -> {
                    val c = f.c
                    val videos = (e.aPoster + e.aVenir + e.dernieres).filter { it.compte == c.id }.distinctBy { it.id }
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Avatar(c, 60); Spacer(Modifier.width(14.dp))
                            Column { Text(c.nom, color = Texte, fontSize = 22.sp, fontWeight = FontWeight.Bold); Text(c.handle, color = Doux) }
                        }
                        StatsChaine(c, e.devise)
                        Text("Vidéos (${videos.size})", color = Doux, fontSize = 13.sp)
                        videos.forEach { v ->
                            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable { changer(Fiche.DeVideo(v)) }.padding(4.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Vignette(v.image, Modifier.width(112.dp).aspectRatio(16f / 9f).clip(RoundedCornerShape(10.dp)))
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(v.titre, color = Texte, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                    Text("${libelle(v.etape)} · ${Temps.heure(v.quand)}" + (v.vues?.let { " · ${nombre(it)} vues" } ?: ""), color = Doux, fontSize = 12.sp)
                                }
                            }
                        }
                        Actions {
                            Button(onClick = { ouvrir(ctx, "https://www.youtube.com/" + c.handle) }) { Text("Ouvrir la chaîne") }
                            OutlinedButton(onClick = fermer) { Text("Fermer") }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Info(label: String, valeur: String) {
    Row { Text("$label : ", color = Doux, fontSize = 14.sp); Text(valeur, color = Texte, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) }
}

@Composable
private fun Actions(contenu: @Composable RowScope.() -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End), content = contenu)
}

@Composable
private fun StatsChaine(c: Chaine, devise: String) {
    Row(Modifier.fillMaxWidth()) {
        listOf("abonnés" to nombre(c.abonnes), "vues" to nombre(c.vues), "revenus" to argent(c.revenus, devise)).forEach { (l, v) ->
            Column(Modifier.weight(1f)) {
                Text(v, color = Texte, fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(l, color = Doux, fontSize = 11.sp)
            }
        }
    }
    val ab = (c.abonnes ?: 0).coerceAtMost(1000)
    Text("Objectif monétisation · ${nombre(c.abonnes ?: 0)} / 1 000 abonnés", color = Doux, fontSize = 12.sp)
    LinearProgressIndicator(progress = { ab / 1000f }, color = Color(c.couleur), trackColor = Surface2,
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(4.dp)))
}

// ---------------------------------------------------------------- sections

@Composable
private fun Accueil(e: Etat, aller: (Section) -> Unit, ouvrir: (Fiche) -> Unit) {
    val large = LocalConfiguration.current.screenWidthDp >= 600
    LazyColumn(contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Logo(48); Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text("Squabot", fontSize = 32.sp, fontWeight = FontWeight.Black, color = Texte)
                    Text("À jour : ${Temps.heure(e.maj)} · publication ${if (e.publication == "auto") "automatique" else "en pause"}", color = Doux, fontSize = 13.sp)
                }
            }
        }
        item {
            val revenus: @Composable (Modifier) -> Unit = { m ->
                Carte(m) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Payments, null, tint = Vert, modifier = Modifier.size(32.dp)); Spacer(Modifier.width(12.dp))
                        Column { Text("Revenus estimés · 30 j", color = Doux, fontSize = 12.sp); Text(argent(e.revenus, e.devise), color = Texte, fontSize = 24.sp, fontWeight = FontWeight.Bold) }
                    }
                    Spacer(Modifier.height(8.dp))
                    e.chaines.forEach { c -> Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable { ouvrir(Fiche.DeChaine(c)) }.padding(vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Avatar(c, 26); Spacer(Modifier.width(10.dp)); Text(c.nom, color = Texte, fontSize = 14.sp, modifier = Modifier.weight(1f))
                        Text(argent(c.revenus, e.devise), color = Vert, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) } }
                }
            }
            val vues: @Composable (Modifier) -> Unit = { m ->
                Carte(m) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Visibility, null, tint = Cyan, modifier = Modifier.size(32.dp)); Spacer(Modifier.width(12.dp))
                        Column { Text("Vues · abonnés", color = Doux, fontSize = 12.sp); Text("${nombre(e.vues.toInt())} · ${nombre(e.abonnes.toInt())}", color = Texte, fontSize = 24.sp, fontWeight = FontWeight.Bold) }
                    }
                    Spacer(Modifier.height(8.dp))
                    e.chaines.forEach { c -> Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable { ouvrir(Fiche.DeChaine(c)) }.padding(vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Avatar(c, 26); Spacer(Modifier.width(10.dp)); Text(c.nom, color = Texte, fontSize = 14.sp, modifier = Modifier.weight(1f))
                        Text("${nombre(c.vues)} vues", color = Cyan, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) } }
                }
            }
            if (large) Row(horizontalArrangement = Arrangement.spacedBy(14.dp), modifier = Modifier.height(IntrinsicSize.Min)) {
                revenus(Modifier.weight(1f).fillMaxHeight()); vues(Modifier.weight(1f).fillMaxHeight())
            } else Column(verticalArrangement = Arrangement.spacedBy(14.dp)) { revenus(Modifier.fillMaxWidth()); vues(Modifier.fillMaxWidth()) }
        }
        item {
            EnTete("L'usine")
            val u = e.usine
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(Triple("En fabrication", u["fabrication"] ?: 0, Section.ATraiter) to Bleu,
                    Triple("À vérifier", u["a_verifier"] ?: 0, Section.ATraiter) to Orange,
                    Triple("Prêtes", u["prete"] ?: 0, Section.APoster) to Violet,
                    Triple("Programmées", u["programmee"] ?: 0, Section.APoster) to Jaune,
                    Triple("En ligne", u["publiee"] ?: 0, Section.Chaines) to Vert).forEach { (t, coul) ->
                    Column(Modifier.weight(1f).height(78.dp).clip(RoundedCornerShape(16.dp)).background(Surface1).border(1.dp, Bord, RoundedCornerShape(16.dp))
                        .clickable { aller(t.third) }.padding(8.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                        Text(t.second.toString(), color = coul, fontSize = 24.sp, fontWeight = FontWeight.Bold)
                        Text(t.first, color = Doux, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
        e.prochaine?.let { p -> item {
            Carte(onClick = { ouvrir(Fiche.DeVideo(p)) }) {
                Text("PROCHAINE PUBLICATION · ${Temps.dans(p.quand).uppercase()}", color = Jaune, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Vignette(p.image, Modifier.width(150.dp).aspectRatio(16f / 9f).clip(RoundedCornerShape(12.dp))); Spacer(Modifier.width(14.dp))
                    Column { Text(p.titre, color = Texte, fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text("${e.chaine(p.compte)?.nom ?: p.compte} · ${Temps.heure(p.quand)}", color = Doux, fontSize = 13.sp) }
                }
            }
        } }
        if (e.dernieres.isNotEmpty()) item {
            EnTete("En ligne", "Voir tout") { aller(Section.Chaines) }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(e.dernieres.take(12)) { CarteVideo(it, e, Modifier.width(260.dp), ouvrir) } }
        }
        if (e.aPoster.isNotEmpty()) item {
            EnTete("À venir", "Voir tout") { aller(Section.APoster) }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(e.aPoster.take(12)) { CarteVideo(it, e, Modifier.width(260.dp), ouvrir) } }
        }
        if (e.sujets.isNotEmpty()) item {
            EnTete("Sujets en vue", "Voir plus") { aller(Section.Sujets) }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) { items(e.sujets.take(12)) { CarteSujet(it, e, Modifier.width(230.dp), ouvrir) } }
        }
        if (e.alertes.isNotEmpty()) item {
            EnTete("À surveiller")
            Carte { e.alertes.forEach { a -> Text("• ${e.chaine(a.optString("compte"))?.nom ?: a.optString("compte")} : ${a.optString("texte")}", color = Orange, fontSize = 14.sp, modifier = Modifier.padding(vertical = 3.dp)) } }
        }
    }
}

@Composable
private fun Grille(titre: String, liste: List<Video>, e: Etat, ouvrir: (Fiche) -> Unit, vide: String = "Rien pour l'instant.") {
    LazyVerticalGrid(GridCells.Adaptive(250.dp), contentPadding = PaddingValues(20.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { EnTete("$titre (${liste.size})") }
        if (liste.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { Text(vide, color = Doux) }
        items(liste, key = { it.id }) { CarteVideo(it, e, Modifier.fillMaxWidth(), ouvrir) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Sujets(e: Etat, ouvrir: (Fiche) -> Unit) {
    var filtre by remember { mutableStateOf<String?>(null) }
    val liste = e.sujets.filter { filtre == null || it.chaine == filtre }
    LazyVerticalGrid(GridCells.Adaptive(220.dp), contentPadding = PaddingValues(20.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column {
                EnTete("Sujets en vue (${liste.size})")
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    item { FilterChip(selected = filtre == null, onClick = { filtre = null }, label = { Text("Toutes") }) }
                    items(e.chaines) { c -> FilterChip(selected = filtre == c.id, onClick = { filtre = c.id }, label = { Text(c.nom) },
                        leadingIcon = { Avatar(c, 18) }) }
                }
            }
        }
        if (liste.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { Text("La veille n'a pas encore retenu de sujet.", color = Doux) }
        items(liste) { CarteSujet(it, e, Modifier.fillMaxWidth(), ouvrir) }
    }
}

@Composable
private fun Tendances(e: Etat, ouvrir: (Fiche) -> Unit) {
    LazyVerticalGrid(GridCells.Adaptive(300.dp), contentPadding = PaddingValues(20.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { EnTete("Tendances du moment") }
        items(e.tendances) { t ->
            Carte(Modifier.fillMaxWidth().height(112.dp), onClick = { ouvrir(Fiche.DeTendance(t)) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(t.sujet, color = Texte, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                    Spacer(Modifier.width(8.dp))
                    Text("%.0f".format(t.score), color = Rose, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(6.dp))
                Text(t.plateformes.joinToString(" · "), color = Doux, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
private fun Chaines(e: Etat, ouvrir: (Fiche) -> Unit) {
    LazyVerticalGrid(GridCells.Adaptive(300.dp), contentPadding = PaddingValues(20.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item(span = { GridItemSpan(maxLineSpan) }) { EnTete("Mes chaînes") }
        items(e.chaines) { c ->
            Carte(Modifier.fillMaxWidth().height(206.dp), onClick = { ouvrir(Fiche.DeChaine(c)) }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Avatar(c, 48); Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(c.nom, color = Texte, fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(c.handle, color = Doux, fontSize = 12.sp, maxLines = 1)
                    }
                }
                Spacer(Modifier.height(12.dp))
                StatsChaine(c, e.devise)
                Spacer(Modifier.height(6.dp))
                Text("${c.publiees} en ligne · ${c.aVenir} programmée(s)", color = Doux, fontSize = 12.sp)
            }
        }
        if (e.dernieres.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) { EnTete("Vidéos en ligne") }
            items(e.dernieres, key = { it.id }) { CarteVideo(it, e, Modifier.fillMaxWidth(), ouvrir) }
        }
    }
}

@Composable
private fun Reglages(e: Etat?, version: Long, majApp: () -> Unit, oublierCle: () -> Unit) {
    LazyColumn(contentPadding = PaddingValues(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { EnTete("Réglages") }
        item { Carte(Modifier.fillMaxWidth()) {
            Text("Publication", color = Doux, fontSize = 12.sp)
            Text(if (e?.publication == "auto") "Automatique : les vidéos partent seules à leur créneau" else "En pause", color = Texte, fontSize = 15.sp)
        } }
        item { Carte(Modifier.fillMaxWidth()) {
            Text("Mise à jour", color = Doux, fontSize = 12.sp)
            Text("Toutes les 30 s quand l'appli est ouverte, toutes les 30 min pour les widgets. Tirer vers le bas pour actualiser.", color = Texte, fontSize = 15.sp)
            Text("Dernier état : ${e?.maj ?: "aucun"}", color = Doux, fontSize = 12.sp)
        } }
        item {
            val ctx = LocalContext.current
            var actif by remember { mutableStateOf(Alertes.actif(ctx)) }
            Carte(Modifier.fillMaxWidth(), onClick = { actif = !actif; Alertes.definirActif(ctx, actif) }) {
                Text("Notifications", color = Doux, fontSize = 12.sp)
                Text(if (actif) "Activées : vidéo en ligne, à relire, paliers de vues · toucher pour couper"
                     else "Coupées · toucher pour les activer", color = Texte, fontSize = 15.sp)
            }
        }
        item { Carte(Modifier.fillMaxWidth(), onClick = majApp) {
            Text("Appli", color = Doux, fontSize = 12.sp)
            Text("Version $version · toucher pour mettre à jour", color = Texte, fontSize = 15.sp)
        } }
        item { Carte(Modifier.fillMaxWidth(), onClick = oublierCle) { Text("Changer le code de l'appli", color = Rose, fontSize = 15.sp, fontWeight = FontWeight.SemiBold) } }
    }
}

@Composable
private fun Bienvenue(valider: (String) -> Unit) {
    var t by remember { mutableStateOf("") }
    val ctx = LocalContext.current
    Box(Modifier.fillMaxSize().safeDrawingPadding().padding(24.dp), contentAlignment = Alignment.Center) {
        Column(Modifier.widthIn(max = 560.dp).fillMaxWidth()) {
            Logo(64); Spacer(Modifier.height(16.dp))
            Text("Squabot", fontSize = 40.sp, fontWeight = FontWeight.Black, color = Texte)
            Spacer(Modifier.height(8.dp))
            Text("Colle le code de l'appli Squabot (Claude te le donne dans la conversation). Il reste sur cet appareil.", color = Doux)
            Text("Version " + runCatching { PackageInfoCompat.getLongVersionCode(ctx.packageManager.getPackageInfo(ctx.packageName, 0)) }.getOrDefault(0L) +
                " · connexion par code", color = Doux, fontSize = 12.sp)
            Spacer(Modifier.height(20.dp))
            OutlinedTextField(t, { t = it }, label = { Text("Code de l'appli") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii), modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(16.dp))
            Button(onClick = { valider(t.trim()) }, enabled = t.trim().length >= 10, modifier = Modifier.fillMaxWidth()) { Text("Continuer") }
        }
    }
}
