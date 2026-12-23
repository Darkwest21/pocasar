package cz.pocasar

import android.content.Context
import android.webkit.WebResourceResponse
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipInputStream

/* Aktualizace uvnitř appky: nový obsah (web.zip z GitHubu) se rozbalí do soukromé složky appky
   a appka ho rovnou načte. Nic do Stažených, žádná instalace, žádné nové oprávnění.
   APK je potřeba jen tehdy, když se změní nativní část (jiný otisk BuildConfig.NATIVE).
   Když nový obsah nenaběhne (nezavolá webOk), appka se sama vrátí k předchozímu z APK. */
object WebUpdate {
    private const val RELEASES = "https://github.com/Darkwest21/pocasar/releases/download/apk-"
    private val busy = AtomicBoolean(false)
    @Volatile private var active = 0
    @Volatile private var confirmed = false
    private var started = false

    private fun prefs(c: Context) = c.getSharedPreferences("web", Context.MODE_PRIVATE)
    private fun dir(c: Context) = File(c.filesDir, "web")

    private fun apk(c: Context): Int = try {
        @Suppress("DEPRECATION")
        c.packageManager.getPackageInfo(c.packageName, 0).versionCode
    } catch (e: Exception) { 0 }

    fun version(c: Context): Int = maxOf(apk(c), active)

    /* Jednou při startu: použije stažený obsah, pokud je novější než APK a patří k téhle nativní části. */
    @Synchronized
    fun start(c: Context) {
        if (started) return
        started = true
        val p = prefs(c)
        val n = p.getInt("n", 0)
        if (n == 0) return
        if (n <= apk(c) || p.getString("nat", null) != BuildConfig.NATIVE || !File(dir(c), "index.html").isFile) { drop(c); return }
        val tries = p.getInt("tries", 0)
        if (tries >= 2) { fail(c, n); return }
        p.edit().putInt("tries", tries + 1).commit()
        active = n
    }

    fun ok(c: Context) {
        confirmed = true
        prefs(c).edit().putInt("tries", 0).apply()
    }

    /* Po načtení stránky: když se stažený obsah neozve, zahodit ho. Vrací true, pokud je potřeba načíst znovu. */
    fun broken(c: Context): Boolean {
        if (active == 0 || confirmed) return false
        fail(c, active)
        return true
    }

    fun loading() { confirmed = false }

    private fun fail(c: Context, n: Int) {
        Log.add(c, "aktualizace: verze $n nenaběhla, vracím předchozí")
        prefs(c).edit().putInt("bad", n).commit()
        drop(c)
    }

    private fun drop(c: Context) {
        active = 0
        prefs(c).edit().remove("n").remove("nat").remove("tries").commit()
        dir(c).deleteRecursively()
    }

    fun handler(c: Context): WebViewAssetLoader.PathHandler {
        val bundled = WebViewAssetLoader.AssetsPathHandler(c)
        return WebViewAssetLoader.PathHandler { path ->
            if (active > 0 && path.startsWith("www/")) {
                val f = File(dir(c), path.removePrefix("www/"))
                if (f.isFile && f.canonicalPath.startsWith(dir(c).canonicalPath + "/")) {
                    return@PathHandler WebResourceResponse(mime(f.name), null, f.inputStream())
                }
            }
            bundled.handle(path)
        }
    }

    private fun mime(name: String) = when (name.substringAfterLast('.').lowercase()) {
        "html" -> "text/html"
        "js" -> "application/javascript"
        "css" -> "text/css"
        "json" -> "application/json"
        "woff2" -> "font/woff2"
        "png" -> "image/png"
        "jpg", "jpeg" -> "image/jpeg"
        "webp" -> "image/webp"
        "svg" -> "image/svg+xml"
        "mp3" -> "audio/mpeg"
        "ogg", "oga" -> "audio/ogg"
        "m4a" -> "audio/mp4"
        "wav" -> "audio/wav"
        else -> "application/octet-stream"
    }

    private fun open(url: String): HttpURLConnection {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 15000
        c.readTimeout = 30000
        c.useCaches = false
        return c
    }

    /* say = text pro obrazovku, needApk = změnila se nativní část, done = nový obsah je připravený. */
    fun update(c: Context, n: Int, say: (String) -> Unit, needApk: () -> Unit, done: () -> Unit) {
        if (!busy.compareAndSet(false, true)) return
        Thread {
            val app = c.applicationContext
            val zip = File(app.cacheDir, "web.zip")
            val fresh = File(app.filesDir, "web.new")
            try {
                if (n == prefs(app).getInt("bad", 0)) { say("Tahle verze nefungovala, nepovedlo se ji spustit. Počkej na další."); return@Thread }
                say("Stahuji novou verzi…")
                val m = open("$RELEASES$n/web.json")
                if (m.responseCode == 404) { needApk(); return@Thread }
                if (m.responseCode != 200) throw Exception("HTTP ${m.responseCode}")
                val meta = JSONObject(m.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
                if (meta.getString("nat") != BuildConfig.NATIVE) { needApk(); return@Thread }
                if (meta.getInt("n") != n) throw Exception("jiné číslo verze")

                val z = open("$RELEASES$n/web.zip")
                if (z.responseCode != 200) throw Exception("HTTP ${z.responseCode}")
                val size = meta.getLong("size")
                val md = MessageDigest.getInstance("SHA-256")
                var got = 0L
                var shown = -1L
                z.inputStream.use { input ->
                    zip.outputStream().use { out ->
                        val b = ByteArray(65536)
                        while (true) {
                            val k = input.read(b)
                            if (k < 0) break
                            out.write(b, 0, k)
                            md.update(b, 0, k)
                            got += k
                            val pct = if (size > 0) got * 100 / size else 0
                            if (pct != shown) { shown = pct; say("Stahuji novou verzi… $pct %") }
                        }
                    }
                }
                val sum = md.digest().joinToString("") { "%02x".format(it) }
                if (got != size || sum != meta.getString("sha256")) throw Exception("soubor nesedí")

                fresh.deleteRecursively()
                fresh.mkdirs()
                ZipInputStream(zip.inputStream()).use { zin ->
                    while (true) {
                        val e = zin.nextEntry ?: break
                        val f = File(fresh, e.name)
                        if (!f.canonicalPath.startsWith(fresh.canonicalPath + "/")) throw Exception("špatná cesta v balíčku")
                        if (e.isDirectory) f.mkdirs() else {
                            f.parentFile?.mkdirs()
                            f.outputStream().use { zin.copyTo(it) }
                        }
                    }
                }
                if (!File(fresh, "index.html").isFile) throw Exception("chybí index.html")
                drop(app)
                if (!fresh.renameTo(dir(app))) throw Exception("nešlo uložit")
                prefs(app).edit().putInt("n", n).putString("nat", BuildConfig.NATIVE).putInt("tries", 0).commit()
                active = n
                Log.add(app, "aktualizace: obsah verze $n nasazen")
                done()
            } catch (e: Exception) {
                Log.add(app, "aktualizace: $e")
                say("Aktualizace se nepovedla. Zkus to znovu.")
            } finally {
                zip.delete()
                fresh.deleteRecursively()
                busy.set(false)
            }
        }.start()
    }
}
