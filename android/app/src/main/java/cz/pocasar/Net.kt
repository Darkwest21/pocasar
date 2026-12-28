package cz.pocasar

import android.content.Context
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/* Stahování pro porovnání přesnosti (měření ČHMÚ a starší předpovědi). Jen povolené adresy, odpovědi se drží 6 hodin, polární záře hodinu. */
object Net {
    private val ALLOWED = listOf("https://opendata.chmi.cz/meteorology/climate/recent/", "https://previous-runs-api.open-meteo.com/v1/forecast?", Sky.KP)
    private const val KEEP = 6 * 3600_000L
    private const val MAX = 8_000_000

    fun allowed(url: String) = url.length < 4000 && !url.contains("..") && ALLOWED.any { url.startsWith(it) }

    private fun name(url: String): String =
        MessageDigest.getInstance("SHA-256").digest(url.toByteArray()).joinToString("") { "%02x".format(it) }

    /* Dvojice (stav, text); 0 = nepovedlo se spojit. */
    @Synchronized
    fun get(c: Context, url: String): Pair<Int, String> {
        if (!allowed(url)) return Pair(403, "")
        val dir = File(c.cacheDir, "net")
        dir.mkdirs()
        val now = System.currentTimeMillis()
        dir.listFiles()?.forEach { if (now - it.lastModified() > KEEP) it.delete() }
        val f = File(dir, name(url))
        if (f.exists() && f.length() > 0 && (url != Sky.KP || now - f.lastModified() < 3600_000L)) return Pair(200, f.readText())
        var con: HttpURLConnection? = null
        return try {
            con = URL(url).openConnection() as HttpURLConnection
            con.connectTimeout = 10_000
            con.readTimeout = 25_000
            val code = con.responseCode
            if (code != 200) return Pair(code, "")
            val b = con.inputStream.use { it.readBytes() }
            if (b.size > MAX) return Pair(413, "")
            val tmp = File(dir, f.name + ".tmp")
            tmp.writeBytes(b)
            tmp.renameTo(f)
            Pair(200, String(b, Charsets.UTF_8))
        } catch (e: Exception) {
            Log.add(c, "přesnost: " + e)
            Pair(0, "")
        } finally { con?.disconnect() }
    }
}
