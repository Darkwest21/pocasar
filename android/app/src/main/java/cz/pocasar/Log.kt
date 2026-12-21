package cz.pocasar

import android.content.Context
import org.json.JSONArray
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/* Krátký záznam posledních kroků a chyb (widget + nativní část) pro hlášení problémů. */
object Log {
    private const val MAX = 150
    @Synchronized
    fun add(c: Context, msg: String) {
        try {
            val p = c.getSharedPreferences("pocasar_log", Context.MODE_PRIVATE)
            val a = try { JSONArray(p.getString("l", "[]")) } catch (e: Exception) { JSONArray() }
            val t = SimpleDateFormat("d.M. HH:mm:ss", Locale.getDefault()).format(Date())
            a.put("$t $msg".take(300))
            val out = JSONArray()
            val from = maxOf(0, a.length() - MAX)
            for (i in from until a.length()) out.put(a.getString(i))
            p.edit().putString("l", out.toString()).apply()
        } catch (e: Exception) { }
    }
    fun get(c: Context): String = try {
        val a = JSONArray(c.getSharedPreferences("pocasar_log", Context.MODE_PRIVATE).getString("l", "[]"))
        (0 until a.length()).joinToString("\n") { a.getString(it) }
    } catch (e: Exception) { "" }
}
