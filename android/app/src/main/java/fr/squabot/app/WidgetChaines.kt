package fr.squabot.app

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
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

/** Widget « Chaînes » : abonnés, vues, vidéos en ligne et programmées, chaîne par chaîne. */
class WidgetChaines : GlanceAppWidget() {
    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val e = Depot.local(context)
        provideContent { GlanceTheme { Contenu(e) } }
    }

    @Composable
    private fun Contenu(e: Etat?) {
        val blanc = ColorProvider(Color.White); val doux = ColorProvider(Color(0x99FFFFFF))
        Column(GlanceModifier.fillMaxSize().cornerRadius(24.dp).background(Color(0xFF1C1C1E)).padding(14.dp)
            .clickable(actionStartActivity<MainActivity>())) {
            Text("CHAÎNES", style = TextStyle(color = ColorProvider(Color(0xFFFF9F0A)), fontSize = 11.sp, fontWeight = FontWeight.Bold))
            Spacer(GlanceModifier.height(6.dp))
            val chaines = e?.chaines ?: emptyList()
            if (chaines.isEmpty()) Text("Ouvre l'appli pour charger", style = TextStyle(color = blanc, fontSize = 14.sp))
            chaines.forEach { c ->
                Row(GlanceModifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(GlanceModifier.defaultWeight()) {
                        Text(c.nom, style = TextStyle(color = blanc, fontSize = 15.sp, fontWeight = FontWeight.Bold))
                        Text("${c.publiees} en ligne · ${c.aVenir} prog.", style = TextStyle(color = doux, fontSize = 11.sp))
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text(nombre(c.abonnes), style = TextStyle(color = ColorProvider(Color(0xFF30D158)), fontSize = 16.sp, fontWeight = FontWeight.Bold))
                        Text("abonnés", style = TextStyle(color = doux, fontSize = 10.sp))
                    }
                    Spacer(GlanceModifier.width(12.dp))
                    Column(horizontalAlignment = Alignment.End) {
                        Text(nombre(c.vues), style = TextStyle(color = ColorProvider(Color(0xFF64D2FF)), fontSize = 16.sp, fontWeight = FontWeight.Bold))
                        Text("vues", style = TextStyle(color = doux, fontSize = 10.sp))
                    }
                }
            }
        }
    }
}

class WidgetChainesRecepteur : GlanceAppWidgetReceiver() {
    override val glanceAppWidget = WidgetChaines()
}
