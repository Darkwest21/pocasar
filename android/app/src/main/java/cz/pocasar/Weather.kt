package cz.pocasar

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

class DayRow(val name: String, val kind: String, val max: String, val min: String)
class Now(val temp: String, val kind: String, val rain: String, val note: String, val days: List<DayRow>, val warn: String = "")

/* Data z Open-Meteo. Poslední odpověď je uložená, widget z ní umí kreslit i bez internetu. */
object Weather {
    private const val HOUR = 3600L
    fun prefs(c: Context) = c.getSharedPreferences("pocasar", Context.MODE_PRIVATE)

    fun url(lat: String, lon: String, src: String) = "https://api.open-meteo.com/v1/forecast?latitude=$lat&longitude=$lon" +
        "&current=temperature_2m,apparent_temperature,weather_code,is_day" +
        "&hourly=temperature_2m,precipitation_probability,precipitation,snowfall,weather_code,is_day,wind_gusts_10m,cloud_cover" +
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunshine_duration" +
        "&timezone=auto&timeformat=unixtime&forecast_days=15" +
        (if (src.isEmpty()) "" else "&models=best_match,$src")

    fun save(c: Context, json: String, at: Long = System.currentTimeMillis()) {
        prefs(c).edit().putString("data", json).putLong("at", at).commit()
        remember(c, json, at)
    }

    /* Více zdrojů složí do stejného tvaru, jako má jeden: čísla průměrem, stav počasí prostředním kódem.
       Kde vybrané zdroje nemají data, doplní se automatika. Stejně počítá index.html. */
    fun blend(raw: String, src: String): String {
        if (src.isEmpty()) return raw
        val j = JSONObject(raw)
        val models = src.split(",")
        fun mix(block: String, names: List<String>): JSONObject {
            val b = j.getJSONObject(block)
            val time = b.getJSONArray("time")
            val o = JSONObject().put("time", time)
            for (n in names) {
                val base = b.optJSONArray(n + "_best_match")
                val arrs = models.mapNotNull { b.optJSONArray(n + "_" + it) }
                val out = JSONArray()
                for (k in 0 until time.length()) {
                    val v = if (n == "is_day") emptyList() else arrs.map { num(it, k) }.filter { !it.isNaN() }
                    val x = when {
                        v.isEmpty() -> if (base == null) Double.NaN else num(base, k)
                        n == "weather_code" -> v.sorted()[(v.size - 1) / 2]
                        else -> v.sum() / v.size
                    }
                    if (x.isNaN()) out.put(JSONObject.NULL)
                    else if (n == "weather_code" || n == "is_day") out.put(x.toInt()) else out.put(x)
                }
                o.put(n, out)
            }
            return o
        }
        return JSONObject().put("utc_offset_seconds", j.optLong("utc_offset_seconds", 0L)).put("timezone", j.getString("timezone"))
            .put("current", j.getJSONObject("current"))
            .put("hourly", mix("hourly", listOf("temperature_2m", "precipitation_probability", "precipitation", "snowfall", "weather_code", "is_day", "wind_gusts_10m", "cloud_cover")))
            .put("daily", mix("daily", listOf("weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "sunshine_duration")))
            .toString()
    }

    /* Vývoj předpovědi: pro každý budoucí den si pamatuje poslední předpověď z každého dne, kdy se stahovalo.
       {"lat,lon": {"2026-12-24": {"2026-12-22": "max;min;srážky"}}} */
    fun remember(c: Context, json: String, at: Long) {
        try {
            val p = prefs(c)
            val j = JSONObject(json)
            val zone = try { ZoneId.of(j.getString("timezone")) } catch (e: Exception) { ZoneOffset.UTC }
            val made = Instant.ofEpochMilli(at).atZone(zone).toLocalDate().toString()
            val off = j.optLong("utc_offset_seconds", 0L)
            val d = j.getJSONObject("daily")
            val time = d.getJSONArray("time")
            val key = p.getString("lat", "") + "," + p.getString("lon", "")
            val all = JSONObject(p.getString("hist", null) ?: "{}")
            val place = all.optJSONObject(key) ?: JSONObject()
            for (k in place.keys().asSequence().toList()) if (k < made) place.remove(k)
            for (k in 0 until time.length()) {
                val date = Instant.ofEpochSecond(time.getLong(k) + off).atZone(ZoneOffset.UTC).toLocalDate().toString()
                if (date < made) continue
                val day = place.optJSONObject(date) ?: JSONObject()
                day.put(made, listOf("temperature_2m_max", "temperature_2m_min", "precipitation_probability_max")
                    .joinToString(";") { n -> num(d.getJSONArray(n), k).let { if (it.isNaN()) "" else it.toString() } })
                place.put(date, day)
            }
            // jiná místa si drží appka sama, tady stačí to hlavní
            p.edit().putString("hist", JSONObject().put(key, place).toString()).commit()
        } catch (e: Exception) { Log.add(c, "vývoj: " + e) }
    }

    /* Smí se teď stahovat? Pauza po odmítnutí serverem platí vždy, mezi pokusy aspoň minuta. */
    fun allowed(now: Long, pauseUntil: Long, lastTry: Long): Boolean = now >= pauseUntil && (now - lastTry >= 60_000L || now < lastTry)

    /* Stáhne předpověď, pokud je uložená starší než maxAge. Volat mimo hlavní vlákno.
       Najednou běží jen jedno stahování, takže tři widgety neudělají tři dotazy. */
    @Synchronized
    fun refresh(c: Context, maxAge: Long): Boolean {
        val p = prefs(c)
        val lat = p.getString("lat", null) ?: return false
        val lon = p.getString("lon", null) ?: return false
        val age = System.currentTimeMillis() - p.getLong("at", 0L)
        if (age in 0 until maxAge) return false
        val t0 = System.currentTimeMillis()
        if (!allowed(t0, p.getLong("pause", 0L), p.getLong("try", 0L))) return false
        p.edit().putLong("try", t0).commit()
        val src = p.getString("src", "") ?: ""
        var con: HttpURLConnection? = null
        return try {
            con = URL(url(lat, lon, src)).openConnection() as HttpURLConnection
            con.connectTimeout = 4000
            con.readTimeout = 4000
            if (con.responseCode == 429) p.edit().putLong("pause", t0 + 30 * 60_000L).commit()
            if (con.responseCode != 200) throw Exception("HTTP " + con.responseCode)
            val t = blend(con.inputStream.bufferedReader().use { it.readText() }, src)
            JSONObject(t).getJSONObject("hourly")
            // místo se mohlo během stahování změnit
            if (p.getString("lat", null) == lat && p.getString("lon", null) == lon && (p.getString("src", "") ?: "") == src) save(c, t)
            true
        } catch (e: Exception) {
            Log.add(c, "widget: stažení selhalo: " + e)
            false
        } finally {
            con?.disconnect()
        }
    }

    fun kind(code: Int, day: Boolean): String = when (code) {
        0, 1 -> if (day) "sun" else "moon"
        2 -> if (day) "part" else "partn"
        45, 48 -> "fog"
        in 51..67, in 80..82 -> "rain"
        in 71..77, 85, 86 -> "snow"
        in 95..99 -> "storm"
        else -> "cloud"
    }

    /* celodenní kód bere nejhorší hodinu; pod 10 % by déšť v ikonce jen mátl */
    fun dayKind(code: Int, prob: Double): String {
        val k = kind(code, true)
        return if (prob < 10 && (k == "rain" || k == "snow" || k == "storm")) "cloud" else k
    }

    /* Radar u hlavního místa pro widget. Vrací true, když se má widget překreslit. */
    fun radar(c: Context): Boolean {
        val p = prefs(c)
        val lat = p.getString("lat", null) ?: return false
        val lon = p.getString("lon", null) ?: return false
        return try {
            val r = Radar.now(c, lat.toDouble(), lon.toDouble(), System.currentTimeMillis()) ?: return false
            keepRadar(c, "$lat,$lon", r.first, r.second)
        } catch (e: Exception) { Log.add(c, "widget: radar: " + e); false }
    }

    fun keepRadar(c: Context, key: String, t: Long, state: Int): Boolean {
        val p = prefs(c)
        if (key != p.getString("lat", "") + "," + p.getString("lon", "")) return false
        p.edit().putString("radK", key).putLong("radT", t).putInt("radS", state).commit()
        return true
    }

    /* co říká radar teď: 2 padá, 1 možná, 0 nic nebo starý snímek; stejně to má index.html */
    private fun radarNow(c: Context, nowMs: Long): Int {
        val p = prefs(c)
        val fresh = nowMs - p.getLong("radT", 0L) in -300_000L until 25 * 60_000L
        return if (fresh && p.getString("radK", "") == p.getString("lat", "") + "," + p.getString("lon", "")) maxOf(0, p.getInt("radS", 0)) else 0
    }

    /* na kdy se ukazují srážky; stejné popisky má index.html */
    fun soon(n: Int): String = when (n) { 0 -> "teď"; 1 -> "za hodinu"; in 2..4 -> "za $n hodiny"; else -> "za $n hodin" }

    private fun deg(v: Double): String = if (v.isNaN()) "–" else v.roundToInt().toString().replace('-', '−') + "°"
    private fun num(a: JSONArray, i: Int): Double = if (i < 0 || i >= a.length() || a.isNull(i)) Double.NaN else a.optDouble(i)

    /* co pro widget hrozí v příštích 12 hodinách: ledovka, jinak sníh v cm; i = právě běžící hodina */
    fun warn(h: JSONObject, i: Int): String {
        val temp = h.getJSONArray("temperature_2m")
        val code = h.getJSONArray("weather_code")
        val mm = h.optJSONArray("precipitation")
        val sn = h.optJSONArray("snowfall")
        var cm = 0.0
        for (k in i until minOf(i + 12, temp.length() - 1)) {
            val s = if (sn == null) Double.NaN else num(sn, k + 1)
            if (!s.isNaN()) cm += s
            val wet = mm != null && num(mm, k + 1) >= 0.1
            if (code.optInt(k + 1, 0) in listOf(56, 57, 66, 67) || (wet && num(temp, k) <= 0.5 && !s.isNaN() && s < 0.05)) return "pozor, ledovka"
        }
        if (cm < 0.5) return ""
        return "sníh asi " + (if (cm < 9.95) String.format(Locale.ROOT, "%.1f", cm).replace('.', ',') else cm.roundToInt().toString()) + " cm"
    }

    fun view(c: Context, nowMs: Long = System.currentTimeMillis()): Now? {
        val raw = prefs(c).getString("data", null) ?: return null
        return try {
            val j = JSONObject(raw)
            val h = j.getJSONObject("hourly")
            val t0 = h.getJSONArray("time").getLong(0)
            val now = nowMs / 1000
            val i = Math.floorDiv(now - t0, HOUR).toInt()
            val temps = h.getJSONArray("temperature_2m")
            if (i < 0 || i >= temps.length()) return null
            val cur = j.getJSONObject("current")
            val fresh = now - cur.getLong("time") < HOUR
            val temp = if (fresh) cur.getDouble("temperature_2m") else num(temps, i)
            val code = if (fresh) cur.getInt("weather_code") else h.getJSONArray("weather_code").optInt(i, 3)
            val day = (if (fresh) cur.optInt("is_day", 1) else h.getJSONArray("is_day").optInt(i, 1)) == 1
            // pravděpodobnost u času T platí pro hodinu PŘED T: právě běžící hodina má index i+1, „za hodinu“ i+2
            val shift = prefs(c).getInt("rOff", 1).coerceIn(0, 12)
            val r = num(h.getJSONArray("precipitation_probability"), i + 1 + shift)
            val at = prefs(c).getLong("at", 0L)
            val zone = try { ZoneId.of(j.getString("timezone")) } catch (e: Exception) { ZoneOffset.UTC }
            val note = if (nowMs - at > 3 * 3600_000L)
                "z " + DateTimeFormatter.ofPattern("d.M. H:mm").withZone(ZoneId.systemDefault()).format(Instant.ofEpochMilli(at))
            else soon(shift)
            val today = Instant.ofEpochSecond(now).atZone(zone).toLocalDate()
            val off = j.optLong("utc_offset_seconds", 0L)
            val d = j.getJSONObject("daily")
            val dt = d.getJSONArray("time")
            val names = listOf("Po", "Út", "St", "Čt", "Pá", "So", "Ne")
            val days = ArrayList<DayRow>()
            for (k in 0 until dt.length()) {
                val date: LocalDate = Instant.ofEpochSecond(dt.getLong(k) + off).atZone(ZoneOffset.UTC).toLocalDate()
                if (!date.isAfter(today) || days.size == 5) continue
                days.add(DayRow(names[date.dayOfWeek.value - 1], dayKind(d.getJSONArray("weather_code").optInt(k, 3), num(d.getJSONArray("precipitation_probability_max"), k)),
                    deg(num(d.getJSONArray("temperature_2m_max"), k)), deg(num(d.getJSONArray("temperature_2m_min"), k))))
            }
            // skutečnost z radaru má přednost před odhadem modelu
            val rad = radarNow(c, nowMs)
            val k = kind(code, day)
            val live = if (rad == 2 && k != "rain" && k != "snow" && k != "storm") (if (!temp.isNaN() && temp.roundToInt() <= 1) "snow" else "rain") else k
            val rain = when {
                shift == 0 && rad == 2 -> "Ano"
                shift == 0 && rad == 1 && (r.isNaN() || r.roundToInt() < 30) -> "Možná"
                r.isNaN() -> "– %"
                else -> String.format(Locale.ROOT, "%d %%", r.roundToInt())
            }
            Now(deg(temp), live, rain, note, days, warn(h, i))
        } catch (e: Exception) {
            Log.add(c, "widget: data nejdou přečíst: " + e)
            null
        }
    }
}
