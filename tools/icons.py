"""Jediný zdroj symbolů počasí: vloží je do index.html a vyrobí obrázky pro widget (tmavé wd_*, světlé wl_*)."""
import re, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
C = 'M14 %d a8 8 0 0 1 -1 -15.9 A11 11 0 0 1 34 %s 9.3 9.3 0 0 1 35 %d Z'
cloud = lambda y: C % (y, y - 18.5, y)
SMALL = 'M13 41 a8 8 0 0 1 -1 -15.9 A11 11 0 0 1 33 22.5 9.3 9.3 0 0 1 34 41 Z'
circ = lambda x, y, r: f'M{x-r} {y} a{r} {r} 0 1 0 {2*r} 0 a{r} {r} 0 1 0 {-2*r} 0 Z'
# (cesta, výplň, čára, tloušťka)
S = {
 'sun': [('M24 4 v5 M24 39 v5 M4 24 h5 M39 24 h5 M9.9 9.9 l3.5 3.5 M34.6 34.6 l3.5 3.5 M38.1 9.9 l-3.5 3.5 M13.4 34.6 l-3.5 3.5', None, 'sun', 4), (circ(24, 24, 9.5), 'sun', None, 0)],
 'moon': [('M31 7 A18 18 0 1 0 42 31 A15 15 0 0 1 31 7 Z', 'moon', None, 0)],
 'part': [('M30 3 v4 M45 18 h-4 M40.6 7.4 l-2.8 2.8 M19.4 7.4 l2.8 2.8', None, 'sun', 3.6), (circ(30, 18, 8.5), 'sun', None, 0), (SMALL, 'cloud', 'bg', 2)],
 'partn': [('M33 4 A12 12 0 1 0 42 21 A10.5 10.5 0 0 1 33 4 Z', 'moon', None, 0), (SMALL, 'cloud', 'bg', 2)],
 'cloud': [(cloud(37), 'cloud', None, 0)],
 'fog': [(cloud(29), 'cloud', None, 0), ('M10 35 h28 M15 42 h18', None, 'fog', 3.6)],
 'rain': [(cloud(31), 'cloud', None, 0), ('M16 36 l-2 6 M25 36 l-2 6 M34 36 l-2 6', None, 'rain', 4)],
 'snow': [(cloud(31), 'cloud', None, 0), (circ(14, 38, 2.4) + ' ' + circ(24, 42, 2.4) + ' ' + circ(34, 38, 2.4), 'rain', None, 0)],
 'storm': [(cloud(30), 'cloud', None, 0), ('M27 30 L19 38 H25 L21 46 L32 36 H26 L30 30 Z', 'sun', 'bg', 1.4)],
}
PAL = {'d': dict(sun='#EBC063', moon='#EBC063', cloud='#F3EEE4', fog='#98A69B', rain='#8FC4A6', bg='#171C19'),
       'l': dict(sun='#D99A1E', moon='#B97F12', cloud='#7D8C82', fog='#7D8C82', rain='#35624F', bg='#EEF1EA')}
svg = ''
for k, ps in S.items():
    svg += f'<symbol id="i-{k}" viewBox="0 0 48 48">' + ''.join(
        f'<path d="{d}" fill="{f"var(--i-{f})" if f else "none"}"' + (f' stroke="var(--i-{s})" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"' if s else '') + '/>' for d, f, s, w in ps) + '</symbol>'
    for t, pal in PAL.items():
        x = '<?xml version="1.0" encoding="utf-8"?>\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="48dp" android:height="48dp" android:viewportWidth="48" android:viewportHeight="48">\n'
        for d, f, s, w in ps:
            x += f'  <path android:pathData="{d}"' + (f' android:fillColor="{pal[f]}"' if f else '') + (f' android:strokeColor="{pal[s]}" android:strokeWidth="{w}" android:strokeLineCap="round" android:strokeLineJoin="round"' if s else '') + ' />\n'
        (ROOT / f'android/app/src/main/res/drawable/w{t}_{k}.xml').write_text(x + '</vector>\n')
p = ROOT / 'index.html'
h = p.read_text()
h, n = re.subn(r'<!--I-->.*?<!--/I-->', lambda m: '<!--I-->' + svg + '<!--/I-->', h, flags=re.S)
assert n == 1
p.write_text(h)
