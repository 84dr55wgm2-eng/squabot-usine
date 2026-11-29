package fr.squabot.app

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.appwidget.updateAll
import coil.compose.AsyncImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val Fond = Color(0xFF000000)
private val Carte = Color(0xFF1C1C1E)
private val Doux = Color(0xFF98989F)
private val Rose = Color(0xFFFF375F)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Rafraichir.planifier(this)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Rose, background = Fond, surface = Carte)) {
                Surface(Modifier.fillMaxSize(), color = Fond) { Appli() }
            }
        }
    }
}

@Composable
private fun Appli() {
    val ctx = LocalContext.current
    val portee = rememberCoroutineScope()
    var cle by remember { mutableStateOf(Depot.cle(ctx)) }
    var etat by remember { mutableStateOf(Depot.local(ctx)) }
    var erreur by remember { mutableStateOf<String?>(null) }
    var charge by remember { mutableStateOf(false) }
    fun recharger() {
        charge = true
        portee.launch {
            val r = withContext(Dispatchers.IO) { Depot.rafraichir(ctx) }
            r.onSuccess { etat = it; erreur = null; WidgetDirect().updateAll(ctx); WidgetChaines().updateAll(ctx) }.onFailure { erreur = it.message }
            charge = false
        }
    }
    LaunchedEffect(cle) { if (cle != null) recharger() }

    if (cle == null) { Bienvenue { Depot.definirCle(ctx, it); cle = it }; return }

    val e = etat
    LazyVerticalGrid(
        columns = GridCells.Adaptive(300.dp),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 48.dp, bottom = 32.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(14.dp),
        modifier = Modifier.fillMaxSize()
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(44.dp).clip(RoundedCornerShape(12.dp))
                    .background(Brush.linearGradient(listOf(Color(0xFFFF9F0A), Rose, Color(0xFF5E5CE6)))),
                    contentAlignment = Alignment.Center) { Text("S", color = Color.White, fontSize = 24.sp, fontWeight = FontWeight.Black) }
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text("Squabot", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.White)
                    Text(e?.maj?.let { "Mis à jour ${Temps.heure(it)}" } ?: "Pas encore de données", color = Doux, fontSize = 13.sp)
                }
                TextButton(onClick = { recharger() }, enabled = !charge) { Text(if (charge) "…" else "Actualiser") }
            }
            erreur?.let { Text(it, color = Color(0xFFFF453A), fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp)) }
        }
        if (e == null) return@LazyVerticalGrid
        item(span = { GridItemSpan(maxLineSpan) }) { Prochaine(e.prochaine) }
        item { Usine(e) }
        items(e.chaines) { CarteChaine(it) }
        if (e.alertes.isNotEmpty()) item(span = { GridItemSpan(maxLineSpan) }) {
            Bloc("À regarder") { e.alertes.forEach { a -> Text("• ${nomChaine(a.optString("compte"))} : ${a.optString("texte")}", color = Color(0xFFFF9F0A), fontSize = 14.sp, modifier = Modifier.padding(vertical = 3.dp)) } }
        }
        if (e.aVenir.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) { Titre("Programmées") }
            items(e.aVenir) { CarteVideo(it) }
        }
        if (e.dernieres.isNotEmpty()) {
            item(span = { GridItemSpan(maxLineSpan) }) { Titre("En ligne") }
            items(e.dernieres) { CarteVideo(it) }
        }
    }
}

@Composable private fun Titre(t: String) = Text(t, color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 10.dp))

@Composable
private fun Bloc(titre: String? = null, contenu: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(Carte).padding(18.dp)) {
        titre?.let { Text(it.uppercase(), color = Doux, fontSize = 12.sp, fontWeight = FontWeight.SemiBold); Spacer(Modifier.height(8.dp)) }
        contenu()
    }
}

@Composable
private fun Prochaine(v: Video?) = Bloc("Prochaine publication") {
    if (v == null) { Text("Rien de programmé pour l'instant", color = Color.White, fontSize = 18.sp); return@Bloc }
    Row(verticalAlignment = Alignment.CenterVertically) {
        v.miniature?.let { AsyncImage(it, null, Modifier.size(128.dp, 72.dp).clip(RoundedCornerShape(12.dp)), contentScale = ContentScale.Crop); Spacer(Modifier.width(14.dp)) }
        Column {
            Text("${nomChaine(v.compte)} · ${Temps.heure(v.quand)} · ${Temps.dans(v.quand)}", color = Color(0xFFFFD60A), fontSize = 14.sp, fontWeight = FontWeight.Medium)
            Text(v.titre, color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun Usine(e: Etat) = Bloc("L'usine") {
    val u = e.usine
    listOf("fabrication" to ("En fabrication" to Color(0xFF64D2FF)), "a_verifier" to ("À vérifier" to Color(0xFFFF9F0A)),
           "prete" to ("Prêtes" to Color(0xFFBF5AF2)), "programmee" to ("Programmées" to Color(0xFFFFD60A)),
           "publiee" to ("En ligne" to Color(0xFF30D158))).forEach { (k, p) ->
        Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
            Text(p.first, color = Color.White, fontSize = 15.sp, modifier = Modifier.weight(1f))
            Text((u[k] ?: 0).toString(), color = p.second, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun CarteChaine(c: Chaine) = Bloc(c.nom) {
    Row {
        Column(Modifier.weight(1f)) { Text(nombre(c.abonnes), color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold); Text("abonnés", color = Doux, fontSize = 12.sp) }
        Column(Modifier.weight(1f)) { Text(nombre(c.vues), color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold); Text("vues", color = Doux, fontSize = 12.sp) }
    }
    Spacer(Modifier.height(6.dp))
    Text("${c.publiees} en ligne · ${c.aVenir} programmée(s)", color = Doux, fontSize = 13.sp)
}

@Composable
private fun CarteVideo(v: Video) {
    val ctx = LocalContext.current
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(Carte)
        .clickable(enabled = v.youtubeId != null) { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://youtu.be/${v.youtubeId}"))) }) {
        v.miniature?.let { AsyncImage(it, null, Modifier.fillMaxWidth().aspectRatio(16f / 9f), contentScale = ContentScale.Crop) }
        Column(Modifier.padding(12.dp)) {
            Text(v.titre, color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(buildString {
                append(nomChaine(v.compte)); append(" · "); append(Temps.heure(v.quand))
                v.vues?.let { append(" · ${nombre(it)} vues") }; v.likes?.let { append(" · ♥ ${nombre(it)}") }
            }, color = Doux, fontSize = 12.sp)
        }
    }
}

@Composable
private fun Bienvenue(valider: (String) -> Unit) {
    var t by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().padding(32.dp), verticalArrangement = Arrangement.Center) {
        Text("Squabot", fontSize = 40.sp, fontWeight = FontWeight.Bold, color = Color.White)
        Spacer(Modifier.height(8.dp))
        Text("Colle la clé GitHub en lecture seule (dépôt squabot, « Contents : Read-only »). Elle reste sur cet appareil.", color = Doux)
        Spacer(Modifier.height(20.dp))
        OutlinedTextField(t, { t = it }, label = { Text("Clé GitHub") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(16.dp))
        Button(onClick = { valider(t) }, enabled = t.length > 20, modifier = Modifier.fillMaxWidth()) { Text("Continuer") }
    }
}
