package cz.pocasar

import android.app.DownloadManager
import android.content.Context

/* Soubor aktualizace je v telefonu vždy nejvýš jeden a jmenuje se pořád stejně:
   - už stažená verze se znovu nestahuje, jen se nabídne k instalaci,
   - novější verze tu starou nahradí,
   - po instalaci se soubor hned smaže. */
object UpdateFile {
    const val NAME = "Pocasar-aktualizace.apk"

    fun version(c: Context): Long = try {
        @Suppress("DEPRECATION")
        c.packageManager.getPackageInfo(c.packageName, 0).versionCode.toLong()
    } catch (e: Exception) { 0L }

    /* Stažení může být hotové, ale soubor mezitím někdo smazal. */
    fun exists(dm: DownloadManager, id: Long): Boolean = try {
        dm.openDownloadedFile(id).use { it.statSize > 0 }
    } catch (e: Exception) { false }

    /* Volá se hned po instalaci nové verze a pro jistotu i při startu appky. */
    fun cleanup(c: Context) {
        try {
            val pr = c.getSharedPreferences("upd", Context.MODE_PRIVATE)
            val id = pr.getLong("id", -1L)
            if (id < 0 || version(c) < pr.getLong("target", Long.MAX_VALUE)) return
            c.getSystemService(DownloadManager::class.java)?.remove(id)
            pr.edit().clear().apply()
            Log.add(c, "aktualizace: verze ${version(c)} nainstalovaná, stažený soubor smazaný")
        } catch (e: Exception) { Log.add(c, "aktualizace: úklid: " + e) }
    }
}
