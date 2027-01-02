package cz.pocasar

import android.Manifest
import android.app.Activity
import android.app.DownloadManager
import android.app.NotificationManager
import android.appwidget.AppWidgetManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Geocoder
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Base64
import android.view.HapticFeedbackConstants
import android.view.View
import android.view.WindowInsets
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import androidx.webkit.WebViewAssetLoader
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var root: FrameLayout
    @Volatile private var lastInstall = 0L
    private val radarRun = AtomicBoolean(false)

    inner class Bridge {
        /* aktualizace uvnitř appky (viz WebUpdate.kt) */
        @JavascriptInterface
        fun webUpdate(n: Int) {
            WebUpdate.update(this@MainActivity, n, { t -> jsMsg(t) },
                { runOnUiThread { web.evaluateJavascript("window.pocApk&&pocApk()", null) } },
                { runOnUiThread { web.clearCache(true); loadWeb() } })
        }

        @JavascriptInterface
        fun webOk() = WebUpdate.ok(this@MainActivity)

        @JavascriptInterface
        fun version(): Int = WebUpdate.version(this@MainActivity)

        /* hlavní místo a jeho poslední předpověď pro widget a ranní upozornění (prázdný text = zatím nejsou data) */
        @JavascriptInterface
        fun saved(lat: String, lon: String, json: String, at: String) {
            val c = applicationContext
            val p = Weather.prefs(c)
            val t = at.toLongOrNull() ?: 0L
            val same = p.getString("lat", null) == lat && p.getString("lon", null) == lon
            if (same && p.getLong("at", 0L) >= t && p.getString("data", null) != null) return
            if (!same) p.edit().putString("lat", lat).putString("lon", lon).remove("data").putLong("at", 0L).putLong("try", 0L).commit()
            if (json.isNotEmpty()) Weather.save(c, json, t)
            Widgets.draw(c)
        }

        /* název hlavního místa pro widget */
        @JavascriptInterface
        fun placeName(name: String) {
            val p = Weather.prefs(applicationContext)
            if (p.getString("name", "") == name) return
            p.edit().putString("name", name.take(60)).commit()
            Widgets.draw(applicationContext)
        }

        /* server odmítl další dotazy: pauza platí i pro widget */
        @JavascriptInterface
        fun pause(minutes: Int) {
            Weather.prefs(applicationContext).edit().putLong("pause", System.currentTimeMillis() + minutes * 60_000L).commit()
        }

        /* radar: snímky chodí po jednom, na konci počet nebo chyba */
        @JavascriptInterface
        fun radar() {
            if (!radarRun.compareAndSet(false, true)) return
            Thread {
                var err = ""
                try {
                    val n = Radar.load(applicationContext, System.currentTimeMillis()) { t, lead, png ->
                        js("window.pocRad&&pocRad(" + t / 1000 + "," + lead + ",'" + Base64.encodeToString(png, Base64.NO_WRAP) + "')")
                    }
                    if (n == 0) err = "ČHMÚ teď nemá čerstvé snímky."
                } catch (e: Exception) {
                    Log.add(this@MainActivity, "radar: " + e)
                    err = "Radar se nepovedlo stáhnout."
                } finally { radarRun.set(false) }
                js("window.pocRadEnd&&pocRadEnd(" + JSONObject.quote(err) + ")")
            }.start()
        }

        /* padá teď něco u místa? Odpověď: klíč místa, čas snímku (0 = nepovedlo se), stav */
        @JavascriptInterface
        fun nowRain(lat: String, lon: String) {
            val la = lat.toDoubleOrNull() ?: return
            val lo = lon.toDoubleOrNull() ?: return
            Thread {
                val r = try { Radar.now(applicationContext, la, lo, System.currentTimeMillis()) } catch (e: Exception) { Log.add(this@MainActivity, "radar teď: " + e); null }
                if (r != null && Weather.keepRadar(applicationContext, "$lat,$lon", r.first, r.second)) Widgets.draw(applicationContext)
                js("window.pocNow&&pocNow(" + JSONObject.quote("$lat,$lon") + "," + (r?.first ?: 0L) + "," + (r?.second ?: 0) + "," + JSONObject.quote(r?.third ?: "") + ")")
            }.start()
        }

        /* záložní kontrola verze bez GitHub API (to má limit dotazů): číslo je v přesměrování */
        @JavascriptInterface
        fun latest() {
            Thread {
                var n = 0
                var con: HttpURLConnection? = null
                try {
                    con = URL("https://github.com/Darkwest21/pocasar/releases/latest").openConnection() as HttpURLConnection
                    con.instanceFollowRedirects = false
                    con.connectTimeout = 8000
                    con.readTimeout = 8000
                    n = Regex("apk-(\\d+)").find(con.getHeaderField("Location") ?: "")?.groupValues?.get(1)?.toIntOrNull() ?: 0
                } catch (e: Exception) { Log.add(this@MainActivity, "verze: " + e) } finally { con?.disconnect() }
                js("window.pocTag&&pocTag($n)")
            }.start()
        }

        @JavascriptInterface
        fun widgetLook(light: Boolean, alpha: Int) {
            Weather.prefs(applicationContext).edit().putBoolean("wLight", light).putInt("wAlpha", alpha).commit()
            Widgets.draw(applicationContext)
        }

        /* ranní upozornění: co hlídat, čas v minutách od půlnoci, hranice srážek v % a nárazů větru v km/h */
        @JavascriptInterface
        fun alerts(rain: Boolean, frost: Boolean, wind: Boolean, at: Int, pct: Int, gust: Int, sky: Boolean, sun: Int) {
            val c = applicationContext
            val p = Weather.prefs(c)
            val same = p.getBoolean("nRain", false) == rain && p.getBoolean("nFrost", false) == frost && p.getBoolean("nWind", false) == wind && p.getInt("nAt", -1) == at && p.getBoolean("nSky", false) == sky && p.getInt("nSun", 0) == sun
            p.edit().putBoolean("nRain", rain).putBoolean("nFrost", frost).putBoolean("nWind", wind).putBoolean("nSky", sky).putInt("nGust", gust).putInt("nAt", at.coerceIn(0, 1439)).putInt("nPct", pct).putInt("nSun", sun.coerceIn(0, 15)).commit()
            Alerts.schedule(c, !same)
        }

        /* zatmění u hlavního místa a síla potřebná pro polární záři, spočítané v appce */
        @JavascriptInterface
        fun sky(json: String) { if (json.length < 20_000) Weather.prefs(applicationContext).edit().putString("sky", json).apply() }

        @JavascriptInterface
        fun notifOk(): Boolean = getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() ?: false

        @JavascriptInterface
        fun askNotif() {
            runOnUiThread { if (Build.VERSION.SDK_INT >= 33) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 12) else js("window.pocNotif&&pocNotif()") }
        }

        @JavascriptInterface
        fun openNotif() {
            runOnUiThread { try { startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)) } catch (e: Exception) { Log.add(this@MainActivity, "nastavení upozornění: " + e) } }
        }

        /* zkouška: pošle hned to, co by přišlo ráno */
        @JavascriptInterface
        fun testAlert() {
            try {
                val t = Alerts.text(applicationContext, System.currentTimeMillis())
                val s = Alerts.sunny(applicationContext, System.currentTimeMillis())
                if (s != null) Alerts.show(applicationContext, s.first, s.second, 12)
                if (t != null || s == null) Alerts.show(applicationContext, t?.first ?: "Dnes nic nehrozí", t?.second ?: "Tohle je jen zkouška. Ráno by telefon mlčel.")
            } catch (e: Exception) { Log.add(this@MainActivity, "zkouška upozornění: " + e) }
        }

        /* zdroje předpovědi oddělené čárkou, prázdné = automaticky; po změně se vývoj i data počítají znovu */
        @JavascriptInterface
        fun sources(list: String) {
            if (!Regex("[a-z0-9_,]*").matches(list)) return
            val p = Weather.prefs(applicationContext)
            if ((p.getString("src", "") ?: "") == list) return
            p.edit().putString("src", list).remove("hist").putLong("at", 0L).putLong("try", 0L).commit()
        }

        /* stažení pro porovnání přesnosti; odpověď přijde do pocGet(id, stav, text) */
        @JavascriptInterface
        fun fetch(id: Int, url: String) {
            Thread {
                val (code, text) = Net.get(applicationContext, url)
                js("window.pocGet&&pocGet($id,$code," + JSONObject.quote(text) + ")")
            }.start()
        }

        /* jemné ťuknutí při přepnutí místa nebo dne (řídí se nastavením telefonu, bez oprávnění) */
        @JavascriptInterface
        fun tap() { runOnUiThread { web.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY) } }

        /* historie předpovědí, kterou na pozadí nasbíral widget */
        @JavascriptInterface
        fun hist(): String = Weather.prefs(applicationContext).getString("hist", null) ?: "{}"

        /* srážky ve widgetu: 0 = teď, 1 = za hodinu, … */
        @JavascriptInterface
        fun rainAt(hours: Int) {
            val p = Weather.prefs(applicationContext)
            if (p.getInt("rOff", 1) == hours) return
            p.edit().putInt("rOff", hours).commit()
            Widgets.draw(applicationContext)
        }

        @JavascriptInterface
        fun addWidget(which: String) {
            val cls = when (which) { "small" -> WidgetSmall::class.java; "strip" -> WidgetStrip::class.java; else -> WidgetBig::class.java }
            runOnUiThread {
                val m = getSystemService(AppWidgetManager::class.java)
                if (m != null && m.isRequestPinAppWidgetSupported) m.requestPinAppWidget(ComponentName(this@MainActivity, cls), null, null)
                else Toast.makeText(this@MainActivity, "Podrž prst na ploše → Widgety → Počasář", Toast.LENGTH_LONG).show()
            }
        }

        @JavascriptInterface
        fun locate() { runOnUiThread { askLocation() } }

        @JavascriptInterface
        fun bars(bg: String, light: Boolean) { runOnUiThread { paintBars(bg, light) } }

        @JavascriptInterface
        fun nativeLog(): String = Log.get(this@MainActivity)

        @JavascriptInterface
        fun copy(t: String) {
            runOnUiThread { getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("Počasář", t)) }
        }

        @JavascriptInterface
        fun openDownloads() { runOnUiThread { this@MainActivity.openDownloads() } }

        @JavascriptInterface
        fun installUpdate(url: String) {
            if (!url.startsWith("https://github.com/Darkwest21/pocasar/")) return
            // pojistka: opakované klepnutí do 30 s jen znovu otevře Stažené
            val now = System.currentTimeMillis()
            if (now - lastInstall < 30_000) { runOnUiThread { this@MainActivity.openDownloads() }; return }
            lastInstall = now
            runOnUiThread {
                if (!dmDownload(url)) try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    jsMsg("Stahuje se v prohlížeči. Pak soubor otevři a dej Aktualizovat. Místo a nastavení zůstanou.")
                } catch (e: Exception) { jsMsg("Nepodařilo se otevřít prohlížeč.") }
            }
        }
    }

    /* ---------- poloha: jen přibližná a jen když je appka otevřená ---------- */
    private fun askLocation() {
        if (checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) findLocation()
        else requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION), 11)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 12) { js("window.pocNotif&&pocNotif()"); return }
        if (requestCode != 11) return
        if (grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) findLocation()
        else jsLoc(null, "Poloha není povolená. Zadej město ručně.")
    }

    private fun findLocation() {
        try {
            val lm = getSystemService(LocationManager::class.java)
            val on = lm?.getProviders(true) ?: emptyList<String>()
            val last = on.mapNotNull { lm?.getLastKnownLocation(it) }.maxByOrNull { it.time }
            if (last != null && System.currentTimeMillis() - last.time < 2 * 60_000L) { jsLoc(last, ""); return }
            val prov = when {
                LocationManager.NETWORK_PROVIDER in on -> LocationManager.NETWORK_PROVIDER
                Build.VERSION.SDK_INT >= 31 && LocationManager.FUSED_PROVIDER in on -> LocationManager.FUSED_PROVIDER
                else -> null
            }
            if (lm == null || prov == null) {
                jsLoc(last, "Zapni v telefonu polohu, nebo zadej město ručně.")
                return
            }
            var done = false
            val li = object : LocationListener {
                override fun onLocationChanged(location: Location) {
                    if (done) return
                    done = true
                    lm.removeUpdates(this)
                    jsLoc(location, "")
                }
                override fun onProviderDisabled(provider: String) {}
                override fun onProviderEnabled(provider: String) {}
                @Deprecated("Deprecated in Java")
                override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}
            }
            lm.requestLocationUpdates(prov, 0L, 0f, li, Looper.getMainLooper())
            Handler(Looper.getMainLooper()).postDelayed({
                if (!done) { done = true; lm.removeUpdates(li); jsLoc(last, "Polohu se nepovedlo zjistit. Zadej město ručně.") }
            }, 12_000)
        } catch (e: SecurityException) {
            jsLoc(null, "Poloha není povolená. Zadej město ručně.")
        } catch (e: Exception) {
            Log.add(this, "poloha: " + e)
            jsLoc(null, "Polohu se nepovedlo zjistit. Zadej město ručně.")
        }
    }

    private fun jsLoc(l: Location?, err: String) {
        Thread {
            var name = ""
            // název obce umí telefon občas napoprvé nezjistit, proto dva pokusy
            if (l != null) for (k in 0 until 2) {
                try {
                    @Suppress("DEPRECATION")
                    val a = Geocoder(this, Locale("cs", "CZ")).getFromLocation(l.latitude, l.longitude, 3) ?: emptyList()
                    name = a.firstNotNullOfOrNull { it.locality } ?: a.firstNotNullOfOrNull { it.subAdminArea } ?: ""
                } catch (e: Exception) { Log.add(this, "název místa: " + e) }
                if (name.isNotEmpty()) break
                if (k == 0) Thread.sleep(800)
            }
            val o = JSONObject()
            if (l != null) { o.put("lat", l.latitude); o.put("lon", l.longitude); o.put("name", name); o.put("at", l.time) } else o.put("err", err)
            js("window.pocLoc&&pocLoc($o)")
        }.start()
    }

    private fun paintBars(bg: String, light: Boolean) {
        val col = try { android.graphics.Color.parseColor(bg) } catch (e: Exception) { return }
        root.setBackgroundColor(col)
        web.setBackgroundColor(col)
        @Suppress("DEPRECATION")
        window.statusBarColor = col
        @Suppress("DEPRECATION")
        window.navigationBarColor = col
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = if (light) View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR else 0
    }

    private fun js(code: String) { runOnUiThread { web.evaluateJavascript(code, null) } }
    private fun jsMsg(t: String) = js("window.pocUpd&&pocUpd(" + JSONObject.quote(t) + ")")

    /* Aktualizace bez oprávnění instalovat: stáhne systémový DownloadManager do Stažených,
       instalaci spustí uživatel klepnutím na oznámení o stažení (instaluje systém, ne Počasář).
       Nová verze při prvním spuštění stažený soubor sama smaže (je to její vlastní stažení). */
    private fun myVersion(): Long = UpdateFile.version(this)

    private fun dmDownload(url: String): Boolean {
        return try {
            val dm = getSystemService(DownloadManager::class.java) ?: return false
            val pr = getSharedPreferences("upd", MODE_PRIVATE)
            val old = pr.getLong("id", -1L)
            val target = Regex("apk-(\\d+)").find(url)?.groupValues?.get(1)?.toLongOrNull() ?: (myVersion() + 1)
            if (old >= 0) {
                val st = dlStatus(dm, old)
                // stejná verze už se stahuje nebo je stažená: nic nemazat, jen ji znovu nabídnout
                val whole = st == DownloadManager.STATUS_SUCCESSFUL && UpdateFile.exists(dm, old)
                if (pr.getLong("target", -1L) == target && (whole || st == DownloadManager.STATUS_RUNNING || st == DownloadManager.STATUS_PENDING || st == DownloadManager.STATUS_PAUSED)) {
                    Log.add(this, "aktualizace: verze $target už je stažená/stahuje se (stav $st), nestahuji znovu")
                    if (whole) downloaded() else Thread { watch(dm, old) }.start()
                    return true
                }
                Log.add(this, "aktualizace: mažu staré stažení id $old (stav $st)")
                try { dm.remove(old) } catch (e: Exception) { }
            }
            val req = DownloadManager.Request(Uri.parse(url))
                .setTitle("Počasář – aktualizace (verze $target)")
                .setDescription("Klepni a dej Instalovat / Aktualizovat")
                .setMimeType("application/vnd.android.package-archive")
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, UpdateFile.NAME)
            val id = dm.enqueue(req)
            pr.edit().putLong("id", id).putLong("target", target).apply()
            Log.add(this, "aktualizace: stahuji verzi $target (id $id), mám ${myVersion()}")
            jsMsg("Stahuji novou verzi…")
            Thread { watch(dm, id) }.start()
            true
        } catch (e: Exception) { false }
    }

    private fun watch(dm: DownloadManager, id: Long) {
        val q = DownloadManager.Query().setFilterById(id)
        for (i in 0 until 600) {
            try {
                dm.query(q)?.use { c ->
                    if (!c.moveToFirst()) { jsMsg("Stahování bylo zrušeno."); return }
                    val st = c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
                    val done = c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR))
                    val tot = c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES))
                    when (st) {
                        DownloadManager.STATUS_SUCCESSFUL -> {
                            Log.add(this, "aktualizace: staženo (id $id)")
                            downloaded()
                            return
                        }
                        DownloadManager.STATUS_FAILED -> {
                            Log.add(this, "aktualizace: stažení selhalo, důvod " + c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON)))
                            jsMsg("Stažení se nepovedlo. Zkus to znovu."); return
                        }
                        else -> if (tot > 0) jsMsg("Stahuji novou verzi… " + (done * 100 / tot) + " %")
                    }
                }
            } catch (e: Exception) { }
            Thread.sleep(500)
        }
    }

    private fun dlStatus(dm: DownloadManager, id: Long): Int = try {
        dm.query(DownloadManager.Query().setFilterById(id))?.use { c ->
            if (c.moveToFirst()) c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)) else -1
        } ?: -1
    } catch (e: Exception) { -1 }

    /* Hotovo: otevře systémový seznam Stažených, kde uživatel klepne na soubor a nainstaluje ho. */
    private fun downloaded() {
        jsMsg("Staženo. Otevírám Stažené soubory: klepni na " + UpdateFile.NAME + " a dej Aktualizovat. (Nebo klepni na oznámení nahoře.) Soubor se smaže až po instalaci.")
        runOnUiThread { openDownloads() }
    }

    fun openDownloads() {
        try {
            startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) { Log.add(this, "aktualizace: nelze otevřít Stažené: " + e.message) }
    }

    /* stažený obsah, který do 20 s neohlásí, že běží, se zahodí a načte se ten z APK */
    private fun loadWeb() {
        WebUpdate.loading()
        web.loadUrl(START_URL)
        web.removeCallbacks(watchdog)
        web.postDelayed(watchdog, 20_000)
    }

    private val watchdog = Runnable { if (WebUpdate.broken(this)) { web.clearCache(true); web.loadUrl(START_URL) } }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        UpdateFile.cleanup(this)
        WebUpdate.start(this)
        web = WebView(this)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.textZoom = 100
        web.addJavascriptInterface(Bridge(), "PocasarApp")
        val loader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebUpdate.handler(applicationContext))
            .build()
        web.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, req: WebResourceRequest): WebResourceResponse? =
                loader.shouldInterceptRequest(req.url)

            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                if (req.url.host == HOST) return false
                try { startActivity(Intent(Intent.ACTION_VIEW, req.url)) } catch (e: Exception) { }
                return true
            }
        }
        root = FrameLayout(this)
        root.addView(web, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        root.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val b = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                v.setPadding(b.left, b.top, b.right, b.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
            }
            insets
        }
        setContentView(root)
        paintBars("#171c19", false)
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT) { doBack() }
        }
        loadWeb()
    }

    override fun onResume() {
        super.onResume()
        // otevřením appky je oznámení vyřízené
        try { getSystemService(NotificationManager::class.java)?.cancelAll() } catch (e: Exception) { }
    }

    private fun doBack() {
        web.evaluateJavascript("window.pocBack?pocBack():false") { r -> if (r != "true") moveTaskToBack(true) }
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() { doBack() }

    companion object {
        const val HOST = "appassets.androidplatform.net"
        const val START_URL = "https://appassets.androidplatform.net/assets/www/index.html"
    }
}
