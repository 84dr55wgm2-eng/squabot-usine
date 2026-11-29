package fr.squabot.app

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
import androidx.glance.layout.Alignment
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider

/** Widget « En direct » : prochaine vidéo + compte à rebours, puis l'usine en une ligne. */
class WidgetDirect : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val e = Depot.local(context)
        provideContent { GlanceTheme { Contenu(e) } }
    }

    @Composable
    private fun Contenu(e: Etat?) {
        val blanc = ColorProvider(Color.White)
        val doux = ColorProvider(Color(0xCCFFFFFF))
        Column(
            GlanceModifier.fillMaxSize().cornerRadius(24.dp).background(Color(0xFF1C1C1E)).padding(14.dp)
                .clickable(actionStartActivity<MainActivity>())
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("● EN DIRECT", style = TextStyle(color = ColorProvider(Color(0xFFFF375F)), fontSize = 11.sp, fontWeight = FontWeight.Bold))
                Spacer(GlanceModifier.width(8.dp))
                Text(e?.maj?.let { "maj ${Temps.heure(it)}" } ?: "ouvre l'appli", style = TextStyle(color = doux, fontSize = 11.sp))
            }
            Spacer(GlanceModifier.height(8.dp))
            val p = e?.prochaine
            if (p != null) {
                Text(nomChaine(p.compte) + " · " + Temps.dans(p.quand), style = TextStyle(color = ColorProvider(Color(0xFFFFD60A)), fontSize = 13.sp, fontWeight = FontWeight.Medium))
                Spacer(GlanceModifier.height(2.dp))
                Text(p.titre, maxLines = 2, style = TextStyle(color = blanc, fontSize = 16.sp, fontWeight = FontWeight.Bold))
            } else {
                Text("Aucune vidéo programmée", style = TextStyle(color = blanc, fontSize = 15.sp, fontWeight = FontWeight.Bold))
            }
            Spacer(GlanceModifier.height(10.dp))
            val u = e?.usine ?: emptyMap()
            Row(GlanceModifier.fillMaxWidth()) {
                Case("Fab.", u["fabrication"] ?: 0, Color(0xFF64D2FF)); Spacer(GlanceModifier.width(6.dp))
                Case("Prog.", u["programmee"] ?: 0, Color(0xFFFFD60A)); Spacer(GlanceModifier.width(6.dp))
                Case("En ligne", u["publiee"] ?: 0, Color(0xFF30D158)); Spacer(GlanceModifier.width(6.dp))
                Case("Alertes", e?.alertes?.size ?: 0, Color(0xFFFF453A))
            }
        }
    }

    @Composable
    private fun Case(nom: String, n: Int, c: Color) {
        Column(GlanceModifier.cornerRadius(12.dp).background(Color(0xFF2C2C2E)).padding(horizontal = 8.dp, vertical = 5.dp)) {
            Text(n.toString(), style = TextStyle(color = ColorProvider(c), fontSize = 16.sp, fontWeight = FontWeight.Bold))
            Text(nom, style = TextStyle(color = ColorProvider(Color(0x99FFFFFF)), fontSize = 10.sp))
        }
    }
}

class WidgetDirectRecepteur : GlanceAppWidgetReceiver() {
    override val glanceAppWidget = WidgetDirect()
}
