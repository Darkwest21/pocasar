package cz.pocasar

import android.content.Context
import android.graphics.BitmapFactory
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale

/* Radar z otevřených dat ČHMÚ: snímek každých 5 minut a balíček s předpovědí na 10 až 60 minut.
   Seznam souborů na serveru má půl megabajtu, proto se názvy skládají z času a zkouší se od nejnovějšího. */
object Radar {
    private const val BASE = "https://opendata.chmi.cz/meteorology/weather/radar/composite/"
    private const val MIN5 = 300_000L
    private const val MAX = 4_000_000

    private fun stamp(ms: Long): String =
        DateTimeFormatter.ofPattern("yyyyMMdd.HHmm", Locale.ROOT).withZone(ZoneOffset.UTC).format(Instant.ofEpochMilli(ms))

    fun pngPath(ms: Long) = "maxz/png_masked/pacz2gmaps3.z_max3d." + stamp(ms) + ".0.png"
    fun tarPath(ms: Long) = "fct_maxz/png_masked/pacz2gmaps3.fct_z_max." + stamp(ms) + ".ft60s10.tar"

    fun isPng(b: ByteArray) = b.size > 60 && b[0] == 0x89.toByte() && b[1] == 0x50.toByte() && b[2] == 0x4E.toByte() && b[3] == 0x47.toByte()

    /* Vrátí dvojice (minuty dopředu, obrázek). Poškozený balíček nesmí shodit appku. */
    fun untar(b: ByteArray): List<Pair<Int, ByteArray>> {
        val out = ArrayList<Pair<Int, ByteArray>>()
        var p = 0
        while (p + 512 <= b.size) {
            val name = String(b, p, 100, Charsets.ISO_8859_1).substringBefore('\u0000')
            if (name.isEmpty()) break
            val size = String(b, p + 124, 12, Charsets.ISO_8859_1).trim(' ', '\u0000').toLongOrNull(8) ?: break
            p += 512
            if (size < 0 || size > b.size - p) break
            val lead = Regex("\\.(\\d{1,3})\\.png$").find(name)?.groupValues?.get(1)?.toIntOrNull()
            if (lead != null && size > 0) {
                val png = b.copyOfRange(p, p + size.toInt())
                if (isPng(png)) out.add(Pair(lead, png))
            }
            p += ((size + 511) / 512 * 512).toInt()
        }
        return out
    }

    /* null = na serveru (ještě) není; jiná chyba se vyhodí */
    private fun get(dir: File, path: String): ByteArray? {
        val f = File(dir, path.substringAfterLast('/'))
        if (f.exists() && f.length() > 0) return f.readBytes()
        val con = URL(BASE + path).openConnection() as HttpURLConnection
        try {
            con.connectTimeout = 8000
            con.readTimeout = 10000
            val code = con.responseCode
            if (code == 404) return null
            if (code != 200) throw Exception("HTTP $code")
            val b = con.inputStream.use { it.readBytes() }
            if (b.size > MAX) throw Exception("moc velký soubor")
            val tmp = File(dir, f.name + ".tmp")
            tmp.writeBytes(b)
            tmp.renameTo(f)
            return b
        } finally { con.disconnect() }
    }

    /* ---------- padá teď něco u místa? Stejná pravidla má index.html pro obrazovku radaru. ---------- */
    private val COL = arrayOf(intArrayOf(56, 0, 112), intArrayOf(48, 0, 168), intArrayOf(0, 0, 252), intArrayOf(0, 108, 192), intArrayOf(0, 160, 0),
        intArrayOf(0, 188, 0), intArrayOf(52, 216, 0), intArrayOf(156, 220, 0), intArrayOf(224, 220, 0), intArrayOf(252, 176, 0),
        intArrayOf(252, 132, 0), intArrayOf(252, 88, 0), intArrayOf(252, 0, 0), intArrayOf(160, 0, 0))

    /* 0 nic, 1–15 síla, 16 popisek, 17 jen ve výšce, 18 mimo dosah */
    fun cls(p: Int): Int {
        if (p ushr 24 < 128) return 0
        val r = p shr 16 and 255
        val g = p shr 8 and 255
        val b = p and 255
        val x = maxOf(r, g, b)
        val n = minOf(r, g, b)
        if (x < 50) return 16
        if (x - n < 14) return if (n > 240) 15 else 18
        if (x - n < 84) return 17
        var k = 0
        var m = Int.MAX_VALUE
        for (i in COL.indices) {
            val c = COL[i]
            val d = (c[0] - r) * (c[0] - r) + (c[1] - g) * (c[1] - g) + (c[2] - b) * (c[2] - b)
            if (d < m) { m = d; k = i }
        }
        return k + 1
    }

    private fun merc(a: Double) = Math.log(Math.tan(Math.PI / 4 + a * Math.PI / 360))
    private fun px(lon: Double) = Math.floor((lon - 11.267) / 8.357 * 598 + 0.5).toInt()
    private fun py(lat: Double) = Math.floor((merc(51.458) - merc(lat)) / (merc(51.458) - merc(48.047)) * 378 + 0.5).toInt()
    fun inside(lat: Double, lon: Double) = lat > 48.05 && lat < 51.45 && lon > 11.27 && lon < 19.62

    /* 2 = padá, 1 = možná (slabé, nebo podle ČHMÚ jen ve výšce), 0 = nic, −1 = mimo dosah. Rozhoduje okolí asi 2 km. */
    fun state(lat: Double, lon: Double, pixel: (Int, Int) -> Int): Int {
        if (!inside(lat, lon)) return -1
        val x = px(lon)
        val y = py(lat)
        var wet = 0
        var weak = 0
        for (a in -2..2) for (b in -2..2) {
            if (x + a !in 0 until 598 || y + b !in 0 until 378) continue
            val k = cls(pixel(x + a, y + b))
            if (a == 0 && b == 0 && k == 18) return -1
            if (k in 3..15) wet++
            if (k in 1..15 || k == 17) weak++
        }
        return if (wet >= 3) 2 else if (weak >= 5) 1 else 0
    }

    /* Třídy barev 5×5 bodů kolem místa. Sílu deště z nich počítá index.html, takže jde ladit bez nové instalace. */
    fun around(lat: Double, lon: Double, pixel: (Int, Int) -> Int): String {
        if (!inside(lat, lon)) return ""
        val x = px(lon)
        val y = py(lat)
        val o = ArrayList<Int>()
        for (b in -2..2) for (a in -2..2) o.add(if (x + a in 0 until 598 && y + b in 0 until 378) cls(pixel(x + a, y + b)) else 0)
        return o.joinToString(",")
    }

    /* Nejnovější snímek pro jedno místo: (čas snímku, stav, okolí), null = radar teď není k mání. */
    @Synchronized
    fun now(c: Context, lat: Double, lon: Double, nowMs: Long): Triple<Long, Int, String>? {
        if (!inside(lat, lon)) return Triple(nowMs, -1, "")
        val dir = File(c.cacheDir, "radar")
        dir.mkdirs()
        dir.listFiles()?.forEach { if (nowMs - it.lastModified() > 2 * 3600_000L) it.delete() }
        for (k in 0 until 4) {
            val t = nowMs / MIN5 * MIN5 - k * MIN5
            val b = get(dir, pngPath(t)) ?: continue
            val im = (if (isPng(b)) BitmapFactory.decodeByteArray(b, 0, b.size) else null) ?: return null
            val top = if (im.width == 680 && im.height == 460) 82 else if (im.width == 598 && im.height == 378) 0 else return null
            val g = { x: Int, y: Int -> im.getPixel(x, y + top) }
            return Triple(t, state(lat, lon, g), around(lat, lon, g))
        }
        return null
    }

    /* Nejdřív pošle nejnovější snímek, pak předpověď a hodinu zpět. Vrací počet snímků. */
    @Synchronized
    fun load(c: Context, now: Long, emit: (Long, Int, ByteArray) -> Unit): Int {
        val dir = File(c.cacheDir, "radar")
        dir.mkdirs()
        dir.listFiles()?.forEach { if (now - it.lastModified() > 2 * 3600_000L) it.delete() }
        var t = now / MIN5 * MIN5
        var png: ByteArray? = null
        for (k in 0 until 5) {
            png = get(dir, pngPath(t))
            if (png != null) break
            t -= MIN5
        }
        if (png == null) return 0
        var n = 0
        if (isPng(png)) { emit(t, 0, png); n++ }
        try {
            // předpověď vychází o chvilku později než snímek, stačí i ta o 5 nebo 10 minut starší
            for (k in 0 until 3) {
                val tar = get(dir, tarPath(t - k * MIN5)) ?: continue
                for ((lead, b) in untar(tar)) {
                    val at = t - k * MIN5 + lead * 60_000L
                    if (lead > 0 && at > t) { emit(at, ((at - t) / 60_000L).toInt(), b); n++ }
                }
                break
            }
        } catch (e: Exception) { Log.add(c, "radar: předpověď: " + e) }
        for (k in 1..6) {
            try {
                val b = get(dir, pngPath(t - k * 2 * MIN5)) ?: continue
                if (isPng(b)) { emit(t - k * 2 * MIN5, 0, b); n++ }
            } catch (e: Exception) { Log.add(c, "radar: starší snímek: " + e) }
        }
        return n
    }
}
