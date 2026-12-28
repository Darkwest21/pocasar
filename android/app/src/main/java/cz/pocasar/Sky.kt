package cz.pocasar

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import kotlin.math.roundToInt

/* Upozornění na oblohu u hlavního místa. Zatmění spočítá appka dopředu a uloží sem (prefs "sky"),
   polární záře se ověřuje večer podle předpovědi NOAA. */
object Sky {
    const val KP = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
    private const val H = 3600_000L

    private fun data(c: Context): JSONObject? = Weather.prefs(c).getString("data", null)?.let { JSONObject(it) }
    private fun zone(j: JSONObject?): ZoneId = try { ZoneId.of(j!!.getString("timezone")) } catch (e: Exception) { ZoneId.systemDefault() }

    /* průměrná oblačnost v %, −1 = předpověď tam nesahá */
    fun cloud(j: JSONObject?, a: Long, b: Long): Int {
        val h = j?.optJSONObject("hourly") ?: return -1
        val t = h.getJSONArray("time")
        val x = h.optJSONArray("cloud_cover") ?: return -1
        val v = (0 until minOf(t.length(), x.length())).filter { t.getLong(it) * 1000 > a - H && t.getLong(it) * 1000 <= b && !x.isNull(it) }.map { x.getDouble(it) }
        return if (v.isEmpty()) -1 else v.average().roundToInt()
    }

    fun cloudText(v: Int) = if (v < 0) "" else if (v < 30) " Má být jasno." else if (v < 70) " Místy budou mraky." else " Asi bude zataženo."

    /* Zatmění v příštích 25 hodinách: (nadpis, text, začátek). Jedno zatmění se hlásí jen jednou. */
    fun eclipse(c: Context, now: Long): Triple<String, String, Long>? {
        val p = Weather.prefs(c)
        val ev = JSONObject(p.getString("sky", null) ?: return null).getJSONArray("ev")
        val j = data(c)
        val z = zone(j)
        val today = Instant.ofEpochMilli(now).atZone(z).toLocalDate()
        for (i in 0 until ev.length()) {
            val e = ev.getJSONObject(i)
            val a = e.getLong("a")
            if (a <= now || a > now + 25 * H || a == p.getLong("skyDone", 0L)) continue
            val day = if (Instant.ofEpochMilli(a).atZone(z).toLocalDate() == today) "Dnes " else "Zítra "
            return Triple(day + e.getString("t").replaceFirstChar { it.lowercase() }, e.getString("x") + cloudText(cloud(j, a, e.getLong("b"))), a)
        }
        return null
    }

    /* nejvyšší Kp z tříhodinových bloků, které zasahují do doby a–b; −1 = není */
    fun kpMax(text: String, a: Long, b: Long): Double {
        val r = JSONArray(text)
        var m = -1.0
        for (i in 0 until r.length()) {
            val o = r.optJSONObject(i)
            val x = r.optJSONArray(i)
            val tag = o?.optString("time_tag") ?: x?.optString(0) ?: continue
            val k = o?.optDouble("kp") ?: x?.optDouble(1) ?: continue
            val t = try { LocalDateTime.parse(tag.replace(' ', 'T')).toInstant(ZoneOffset.UTC).toEpochMilli() } catch (e: Exception) { continue }
            if (!k.isNaN() && t < b && t + 3 * H > a) m = maxOf(m, k)
        }
        return m
    }

    /* Polární záře dnes v noci: jen když na ni v tomhle místě síla stačí a nemá být zataženo. */
    fun aurora(c: Context, now: Long, text: String): Pair<String, String>? {
        val need = JSONObject(Weather.prefs(c).getString("sky", null) ?: return null).optDouble("need", 99.0)
        val j = data(c) ?: return null
        val h = j.getJSONObject("hourly")
        val t = h.getJSONArray("time")
        val d = h.getJSONArray("is_day")
        val dark = (0 until t.length()).filter { t.getLong(it) * 1000 in now - H..now + 12 * H && d.optInt(it, 1) == 0 }.map { t.getLong(it) * 1000 }
        if (dark.isEmpty()) return null
        val a = maxOf(now, dark.first())
        val b = dark.last() + H
        val k = kpMax(text, a, b)
        val cl = cloud(j, a, b)
        if (k < need - .34 || cl >= 80) return null
        return Pair("Dnes v noci možná polární záře", "Síla ${k.roundToInt()} z 9, u tebe stačí ${need.roundToInt()}." + cloudText(cl) + " Koukej na sever, dál od světel. Jistá není nikdy.")
    }
}
