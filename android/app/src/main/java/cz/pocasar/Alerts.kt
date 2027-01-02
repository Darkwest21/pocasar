package cz.pocasar

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import kotlin.math.roundToInt

class AlertReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val app = c.applicationContext
        if (i.action == Alerts.EVENING) { evening(app); return }
        if (i.action != Alerts.FIRE) {
            // restart telefonu, nová verze, změna času
            if (i.action == Intent.ACTION_MY_PACKAGE_REPLACED) {
                UpdateFile.cleanup(app)
                Widgets.draw(app)
                try { Alerts.show(app, "Počasář je aktualizovaný", "Klepni a otevři novou verzi", 9) } catch (e: Exception) { }
            }
            Alerts.schedule(app, i.action == Intent.ACTION_TIME_CHANGED || i.action == Intent.ACTION_TIMEZONE_CHANGED)
            return
        }
        Alerts.morning(app, true)
        val pending = goAsync()
        Thread {
            try {
                Weather.refresh(app, 30 * 60_000L)
                Widgets.draw(app)
                val t = Alerts.text(app, System.currentTimeMillis())
                if (t != null) Alerts.show(app, t.first, t.second)
                Alerts.sunny(app, System.currentTimeMillis())?.let { Alerts.show(app, it.first, it.second, 12) }
                if (Weather.prefs(app).getBoolean("nSky", false)) Sky.eclipse(app, System.currentTimeMillis())?.let {
                    Alerts.show(app, it.first, it.second, 10)
                    Weather.prefs(app).edit().putLong("skyDone", it.third).commit()
                }
                Log.add(app, "ráno: " + (if (t == null) "nic nehrozí" else "upozornění odesláno"))
            } catch (e: Exception) { Log.add(app, "ráno: chyba " + e) } finally { pending.finish() }
        }.start()
    }

    private fun evening(app: Context) {
        Alerts.evening(app, true)
        val pending = goAsync()
        Thread {
            try {
                val (code, text) = Net.get(app, Sky.KP)
                if (code != 200) throw Exception("HTTP $code")
                Weather.refresh(app, 60 * 60_000L)
                val t = Sky.aurora(app, System.currentTimeMillis(), text)
                if (t != null) Alerts.show(app, t.first, t.second, 11)
                Log.add(app, "večer: " + (if (t == null) "polární záře ne" else "upozornění odesláno"))
            } catch (e: Exception) { Log.add(app, "večer: chyba " + e) } finally { pending.finish() }
        }.start()
    }
}

/* Ranní upozornění na srážky, vítr a mráz. Když nic nehrozí, telefon mlčí. */
object Alerts {
    const val FIRE = "cz.pocasar.RANO"
    const val EVENING = "cz.pocasar.VECER"
    private const val DUSK = 19 * 60
    private const val LATE = 3 * 3600_000L

    fun on(c: Context) = Weather.prefs(c).let { it.getBoolean("nRain", false) || it.getBoolean("nFrost", false) || it.getBoolean("nWind", false) || it.getBoolean("nSky", false) || it.getInt("nSun", 0) > 0 }

    fun next(now: Long, minutes: Int, zone: ZoneId): Long {
        val z = Instant.ofEpochMilli(now).atZone(zone)
        val t = z.toLocalDate().atTime(minutes / 60, minutes % 60)
        val a = t.atZone(zone).toInstant().toEpochMilli()
        return if (a > now) a else t.plusDays(1).atZone(zone).toInstant().toEpochMilli()
    }

    /* Budík je nepřesný (bez zvláštního oprávnění). Zpožděný, ještě nedoručený budík se nesmí přeplánovat na zítra. */
    fun plan(now: Long, planned: Long, minutes: Int, zone: ZoneId, reset: Boolean): Long =
        if (!reset && planned > now - LATE) planned else next(now, minutes, zone)

    fun schedule(c: Context, reset: Boolean) { morning(c, reset); evening(c, reset) }
    fun morning(c: Context, reset: Boolean) = arm(c, FIRE, 7, "nNext", Weather.prefs(c).getInt("nAt", 390), on(c), reset)
    fun evening(c: Context, reset: Boolean) = arm(c, EVENING, 12, "nNext2", DUSK, Weather.prefs(c).getBoolean("nSky", false), reset)

    private fun arm(c: Context, action: String, id: Int, key: String, minutes: Int, on: Boolean, reset: Boolean) {
        try {
            val p = Weather.prefs(c)
            val am = c.getSystemService(AlarmManager::class.java) ?: return
            val pi = PendingIntent.getBroadcast(c, id, Intent(c, AlertReceiver::class.java).setAction(action),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            if (!on) { am.cancel(pi); p.edit().putLong(key, 0L).commit(); return }
            val now = System.currentTimeMillis()
            val at = plan(now, p.getLong(key, 0L), minutes, ZoneId.systemDefault(), reset)
            p.edit().putLong(key, at).commit()
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, maxOf(at, now + 2000), pi)
        } catch (e: Exception) { Log.add(c, "upozornění: nejde naplánovat: " + e) }
    }

    /* Nadpis a text upozornění, nebo null, když nic nehrozí. Srážky a vítr do půlnoci, mráz na 24 hodin dopředu. */
    fun text(c: Context, nowMs: Long): Pair<String, String>? {
        val p = Weather.prefs(c)
        val j = JSONObject(p.getString("data", null) ?: return null)
        val zone = try { ZoneId.of(j.getString("timezone")) } catch (e: Exception) { ZoneOffset.UTC }
        val h = j.getJSONObject("hourly")
        val time = h.getJSONArray("time")
        val prob = h.getJSONArray("precipitation_probability")
        val temp = h.getJSONArray("temperature_2m")
        val code = h.getJSONArray("weather_code")
        val now = nowMs / 1000
        val n = time.length()
        val first = Math.floorDiv(now - time.getLong(0), 3600L).toInt()
        if (first < 0 || first >= n) return null
        val hm = DateTimeFormatter.ofPattern("H:mm").withZone(zone)
        val at = { k: Int -> hm.format(Instant.ofEpochSecond(time.getLong(0) + k * 3600L)) }
        val midnight = Instant.ofEpochSecond(now).atZone(zone).toLocalDate().plusDays(1).atStartOfDay(zone).toEpochSecond()
        // srážky i nárazy větru v hodině začínající v k mají u Open-Meteo čas k+1
        val after = { a: JSONArray?, k: Int -> if (a == null || k + 1 >= n || k + 1 >= a.length() || a.isNull(k + 1)) -1 else a.optDouble(k + 1).roundToInt() }
        val titles = ArrayList<String>()
        val lines = ArrayList<String>()
        // nejhorší hodina dneška a souvislý úsek kolem ní nad hranicí: (hodina, hodnota, "od … do …")
        fun span(a: JSONArray?, lim: Int): Triple<Int, Int, String>? {
            val best = (first until n).filter { time.getLong(it) < midnight }.maxByOrNull { after(a, it) } ?: return null
            if (after(a, best) < lim) return null
            var from = best
            while (from > first && after(a, from - 1) >= lim) from--
            var to = best
            while (to + 1 < n && time.getLong(to + 1) < midnight && after(a, to + 1) >= lim) to++
            val end = if (to + 1 < n && time.getLong(to + 1) >= midnight) "půlnoci" else at(to + 1)
            return Triple(best, after(a, best), (if (from == first) "už teď" else "od " + at(from)) + " do " + end)
        }
        if (p.getBoolean("nRain", false)) span(prob, p.getInt("nPct", 50))?.let { (best, v, whenText) ->
            val what = when (Weather.kind(code.optInt(best, 3), true)) { "snow" -> "Sníh"; "rain" -> "Déšť"; "storm" -> "Bouřka"; else -> "Srážky" }
            titles.add("$what $v %")
            lines.add("Srážky $whenText, nejvíc $v %.")
        }
        if (p.getBoolean("nWind", false)) span(h.optJSONArray("wind_gusts_10m"), p.getInt("nGust", 50))?.let { (_, v, whenText) ->
            titles.add("Vítr $v km/h")
            lines.add("Silné nárazy větru $whenText, nejvíc $v km/h.")
        }
        if (p.getBoolean("nFrost", false)) {
            val day = first until minOf(n, first + 24)
            val ice = day.firstOrNull { code.optInt(it, 0) in listOf(56, 57, 66, 67) }
            if (ice != null) {
                titles.add("Náledí")
                lines.add("Mrznoucí déšť kolem " + at(ice) + ", pozor na náledí.")
            }
            val cold = day.filter { !temp.isNull(it) }.minByOrNull { temp.optDouble(it) }
            if (cold != null && temp.optDouble(cold) < 0) {
                val r = temp.optDouble(cold).roundToInt()
                titles.add(if (r == 0) "Mráz kolem 0°" else "Mráz −" + -r + "°")
                lines.add("Nejchladněji kolem " + at(cold) + ".")
            }
        }
        if (titles.isEmpty()) return null
        val age = nowMs - p.getLong("at", 0L)
        if (age > 6 * 3600_000L) lines.add("Bez internetu, předpověď je " + age / 3600_000L + " h stará.")
        return Pair(titles.joinToString(" · "), lines.joinToString("\n"))
    }

    /* Hezký den: jen když má dnes slunce svítit aspoň tolik hodin, kolik si nastavil (nSun, 0 = vypnuto), a spíš nepršet. */
    fun sunny(c: Context, nowMs: Long): Pair<String, String>? {
        val p = Weather.prefs(c)
        val need = p.getInt("nSun", 0)
        if (need <= 0 || nowMs - p.getLong("at", 0L) > 12 * 3600_000L) return null
        val j = JSONObject(p.getString("data", null) ?: return null)
        val zone = try { ZoneId.of(j.getString("timezone")) } catch (e: Exception) { ZoneOffset.UTC }
        val d = j.getJSONObject("daily")
        val dt = d.getJSONArray("time")
        val off = j.optLong("utc_offset_seconds", 0L)
        val today = Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate()
        val k = (0 until dt.length()).firstOrNull { Instant.ofEpochSecond(dt.getLong(it) + off).atZone(ZoneOffset.UTC).toLocalDate() == today } ?: return null
        val su = d.optJSONArray("sunshine_duration")?.optDouble(k) ?: return null
        if (su.isNaN() || su < need * 3600.0 || d.getJSONArray("precipitation_probability_max").optDouble(k) >= 50) return null
        val lines = ArrayList<String>()
        val max = d.getJSONArray("temperature_2m_max").optDouble(k)
        lines.add("Asi " + (su / 3600).roundToInt() + " h slunce" + (if (max.isNaN()) "" else ", až " + max.roundToInt().toString().replace('-', '−') + "°") + ".")
        // první aspoň dvouhodinový úsek jasné oblohy za světla
        val h = j.getJSONObject("hourly")
        val time = h.getJSONArray("time")
        val cloud = h.optJSONArray("cloud_cover")
        val day = h.getJSONArray("is_day")
        if (cloud != null) {
            val clear = { i: Int -> day.optInt(i, 0) == 1 && !cloud.isNull(i) && cloud.optDouble(i) <= 35 && Instant.ofEpochSecond(time.getLong(i)).atZone(zone).toLocalDate() == today }
            val hm = DateTimeFormatter.ofPattern("H:mm").withZone(zone)
            var i = maxOf(0, Math.floorDiv(nowMs / 1000 - time.getLong(0), 3600L).toInt())
            while (i < time.length()) {
                if (clear(i)) {
                    var e = i
                    while (e + 1 < time.length() && clear(e + 1)) e++
                    if (e > i) { lines.add("Jasno od " + hm.format(Instant.ofEpochSecond(time.getLong(i))) + " do " + hm.format(Instant.ofEpochSecond(time.getLong(e))) + "."); break }
                    i = e
                }
                i++
            }
        }
        return Pair("Dnes bude hezky, běž ven ☀️", lines.joinToString(" "))
    }

    fun show(c: Context, title: String, body: String, id: Int = 7) {
        val nm = c.getSystemService(NotificationManager::class.java) ?: return
        // bez čísla u ikonky; u už založeného kanálu to Android změnit nedovolí, proto nové kanály a staré pryč
        nm.deleteNotificationChannel("rano")
        nm.deleteNotificationChannel("upd")
        val sky = id == 10 || id == 11
        val ch = if (id == 12) "hezky" else if (sky) "obloha" else if (id == 9) "upd2" else "rano2"
        val channel = NotificationChannel(ch, if (id == 12) "Hezké dny" else if (sky) "Zatmění a polární záře" else if (id == 9) "Aktualizace" else "Ranní upozornění", NotificationManager.IMPORTANCE_DEFAULT)
        channel.setShowBadge(false)
        nm.createNotificationChannel(channel)
        val open = PendingIntent.getActivity(c, 8,
            Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        nm.notify(id, Notification.Builder(c, ch).setSmallIcon(if (id == 12) R.drawable.wd_sun else if (sky) R.drawable.wd_moon else R.drawable.wd_rain).setColor(0xFF35624F.toInt())
            .setContentTitle(title).setContentText(body.replace("\n", " ")).setStyle(Notification.BigTextStyle().bigText(body))
            .setContentIntent(open).setAutoCancel(true).build())
    }
}
