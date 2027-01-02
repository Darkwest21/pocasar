package cz.pocasar

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.view.View
import android.widget.RemoteViews
import java.util.concurrent.atomic.AtomicBoolean

class WidgetBig : BaseWidget()
class WidgetSmall : BaseWidget()
class WidgetStrip : BaseWidget()

open class BaseWidget : AppWidgetProvider() {
    override fun onUpdate(c: Context, mgr: AppWidgetManager, ids: IntArray) {
        val app = c.applicationContext
        Widgets.draw(app)
        Alerts.schedule(app, false)
        val pending = goAsync()
        val done = AtomicBoolean(false)
        val fin = { if (done.compareAndSet(false, true)) try { pending.finish() } catch (e: Exception) { } }
        // vysílání držíme nejvýš 8 s, jinak by Android mohl hlásit, že aplikace nereaguje
        Handler(Looper.getMainLooper()).postDelayed({ fin() }, 8000)
        Thread {
            try { 
                if (Weather.refresh(app, 20 * 60_000L)) Widgets.draw(app)
                if (Weather.radar(app)) Widgets.draw(app)
            } finally { fin() }
        }.start()
    }
}

object Widgets {
    private val DAY = listOf(
        intArrayOf(R.id.d0, R.id.d0n, R.id.d0i, R.id.d0t), intArrayOf(R.id.d1, R.id.d1n, R.id.d1i, R.id.d1t),
        intArrayOf(R.id.d2, R.id.d2n, R.id.d2i, R.id.d2t), intArrayOf(R.id.d3, R.id.d3n, R.id.d3i, R.id.d3t),
        intArrayOf(R.id.d4, R.id.d4n, R.id.d4i, R.id.d4t))

    private fun icon(kind: String, light: Boolean): Int = when (kind) {
        "sun" -> if (light) R.drawable.wl_sun else R.drawable.wd_sun
        "moon" -> if (light) R.drawable.wl_moon else R.drawable.wd_moon
        "part" -> if (light) R.drawable.wl_part else R.drawable.wd_part
        "partn" -> if (light) R.drawable.wl_partn else R.drawable.wd_partn
        "fog" -> if (light) R.drawable.wl_fog else R.drawable.wd_fog
        "rain" -> if (light) R.drawable.wl_rain else R.drawable.wd_rain
        "snow" -> if (light) R.drawable.wl_snow else R.drawable.wd_snow
        "storm" -> if (light) R.drawable.wl_storm else R.drawable.wd_storm
        else -> if (light) R.drawable.wl_cloud else R.drawable.wd_cloud
    }

    @Synchronized
    fun draw(c: Context) {
        val mgr = AppWidgetManager.getInstance(c) ?: return
        val p = Weather.prefs(c)
        val light = p.getBoolean("wLight", false)
        val alpha = p.getInt("wAlpha", 100).coerceIn(0, 100) * 255 / 100
        val ink = Color.parseColor(if (light) "#1D2A22" else "#DFE6DD")
        val mute = Color.parseColor(if (light) "#4D5B51" else "#98A69B")
        val accent = Color.parseColor(if (light) "#35624F" else "#8FC4A6")
        val now = Weather.view(c)
        val place = p.getString("name", "") ?: ""
        val sets = listOf(WidgetBig::class.java to R.layout.widget_big, WidgetSmall::class.java to R.layout.widget_small, WidgetStrip::class.java to R.layout.widget_strip)
        for ((cls, layout) in sets) {
            try {
                val ids = mgr.getAppWidgetIds(ComponentName(c, cls))
                if (ids.isEmpty()) continue
                val v = RemoteViews(c.packageName, layout)
                v.setInt(R.id.bg, "setColorFilter", Color.parseColor(if (light) "#EEF1EA" else "#171C19"))
                v.setInt(R.id.bg, "setImageAlpha", alpha)
                v.setTextColor(R.id.temp, ink)
                v.setTextColor(R.id.rain, accent)
                v.setTextColor(R.id.note, mute)
                v.setTextViewText(R.id.temp, now?.temp ?: "–")
                v.setTextViewText(R.id.rain, now?.rain ?: "– %")
                val base = if (now == null) "otevři Počasář" else if (place.isEmpty()) now.note else now.note + " · " + place
                val warn = now?.warn ?: ""
                // místo jen na jeden řádek (ať se nic neuřízne): varování nahradí „za hodinu“
                v.setTextViewText(R.id.note, if (warn.isEmpty()) base else if (place.isEmpty() || layout == R.layout.widget_strip) warn else "$warn · $place")
                v.setImageViewResource(R.id.icon, icon(now?.kind ?: "cloud", light))
                if (layout == R.layout.widget_big) {
                    v.setInt(R.id.line, "setBackgroundColor", Color.parseColor(if (light) "#C5CDC1" else "#33403A"))
                    for ((k, id) in DAY.withIndex()) {
                        val d = now?.days?.getOrNull(k)
                        v.setViewVisibility(id[0], if (d == null) View.INVISIBLE else View.VISIBLE)
                        if (d == null) continue
                        v.setTextViewText(id[1], d.name)
                        v.setTextColor(id[1], mute)
                        v.setImageViewResource(id[2], icon(d.kind, light))
                        val s = SpannableString(d.max + " " + d.min)
                        s.setSpan(ForegroundColorSpan(mute), d.max.length, s.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                        v.setTextColor(id[3], ink)
                        v.setTextViewText(id[3], s)
                    }
                }
                v.setOnClickPendingIntent(R.id.root, PendingIntent.getActivity(c, 1,
                    Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
                mgr.updateAppWidget(ids, v)
            } catch (e: Exception) { Log.add(c, "widget: kreslení selhalo: " + e) }
        }
    }
}
