package cz.pocasar

import android.content.Context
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
