"""Projde celou appku v prohlížeči s falešným počasím a GitHubem."""
import json, math, pathlib, re, sys
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
NOW = 1797888600  # 21. 12. 2026 22:30 v Praze
MID = 1797807600  # půlnoc v Praze
def fc(off=3600):
    n = 168
    return {"utc_offset_seconds": off, "timezone": "Europe/Prague",
      "current": {"time": NOW - 300, "temperature_2m": -0.4, "apparent_temperature": -4.6, "weather_code": 2, "is_day": 0},
      "hourly": {"time": [MID + k*3600 for k in range(n)], "temperature_2m": [round(3*math.sin(k/4), 1) for k in range(n)],
                 "precipitation_probability": [k % 101 for k in range(n)], "precipitation": [[0, .04, .2, 1.25, 12.4][k % 5] for k in range(n)], "weather_code": [[0,2,3,45,61,73,95][k % 7] for k in range(n)], "is_day": [int(8 <= k % 24 < 16) for k in range(n)], "wind_gusts_10m": [k + 0.4 for k in range(n)], "cloud_cover": [10] * n},
      "daily": {"time": [MID + k*86400 for k in range(7)], "weather_code": [61,3,0,0,2,73,45], "temperature_2m_max": [4,3,2,1,3,-10,0], "temperature_2m_min": [0,-1,-4,-5,-12,-15,-3], "precipitation_probability_max": [70,30,5,0,100,None,20]}}
def multi(u):
    """Odpověď pro více zdrojů: každý model posune hodnoty, ICON končí po 3 dnech."""
    j = fc(); ms = u.split("&models=")[1].split(","); add = {m: 10 * i for i, m in enumerate(ms)}
    for b, step in (("hourly", 24), ("daily", 1)):
        o = {"time": j[b]["time"]}
        for n, a in j[b].items():
            if n == "time": continue
            for m in ms: o[f"{n}_{m}"] = [None if v is None or (m == "icon_seamless" and k >= 3 * step) or (n.startswith("wind") and "aifs" in m) else v if n in ("weather_code", "is_day") else v + add[m] for k, v in enumerate(a)]
        j[b] = o
    return j
# ---- přesnost: měření ČHMÚ a dřívější předpovědi s předem danou chybou ----
import datetime as dt
SRCM = ["best_match","ecmwf_ifs025","ecmwf_aifs025_single","icon_seamless","gfs_seamless","gem_seamless","ukmo_seamless"]
UT = dt.timezone.utc; LASTD = dt.date(2026, 12, 19)
truth = lambda d: (5 + d.toordinal() % 7 + .3, -3 + d.toordinal() % 5 - .2, [0, 0, 2.5, 0.2][d.toordinal() % 4])
def chmi(u):
    n = u.split("/")[-1]
    if n.startswith("meta1-"):
        if n != "meta1-20261219.json": return 404, ""
        rows = [["0-203-0-9", "X", "Jen srážky", 14.43, 50.09, 200.0, ""], ["0-203-0-1", "Y", "Praha test", 14.5, 50.1, 200.0, ""], ["0-20000-0-2", "Z", "Daleko", 17.6, 49.2, 200.0, ""]]
        return 200, json.dumps({"data": {"data": {"header": "WSI,GH_ID,FULL_NAME,GEOGR1,GEOGR2,ELEVATION,BEGIN_DATE", "values": rows}}})
    m = re.fullmatch(r"dly-(0-\d+-0-\d+)-(\d{4})(\d\d)\.json", n); w, y, mo = m[1], int(m[2]), int(m[3])
    if (mo == 12) != ("/daily/dly" in u) or w == "0-20000-0-2": return 404, ""
    v = []; d = dt.date(y, mo, 1)
    while d.month == mo and d <= LASTD:
        x = truth(d)
        for e, h, q in (("TMA", 20, x[0]), ("TMI", 20, x[1]), ("SRA", 6, x[2])):
            if e == "SRA" or w == "0-203-0-1": v.append([w, e, f"{h:02}:00", f"{d}T{h:02}:00:00Z", "" if d == dt.date(2026, 12, 5) and e == "TMA" else q, "", 0.0])
        d += dt.timedelta(1)
    return 200, json.dumps({"data": {"data": {"header": "STATION,ELEMENT,VTYPE,DT,VAL,FLAG,QUALITY", "values": v}}})
def prev(u):
    a, b = (dt.datetime.fromisoformat(re.search(k + r"=([\d-]+)", u)[1]).replace(tzinfo=UT) for k in ("start_date", "end_date")); n = int((b - a).days + 1) * 24
    H = {"time": [int(a.timestamp()) + 3600 * k for k in range(n)]}
    for l in (1, 3, 7):
        for i, m in enumerate(SRCM):
            T, R = [], []
            for k in range(n):
                z = a + dt.timedelta(hours=k); dT = (z + dt.timedelta(hours=3)).date(); dR = (z - dt.timedelta(hours=7)).date(); x = truth(dT); wet = truth(dR)[2] >= .5
                if i and dR.toordinal() % (i + 2) == 0: wet = not wet  # každý model se plete jinak často
                off = i * l * .5; T.append(x[0] + off if (z.hour == 13) else x[1] - off if z.hour == 5 else (x[0] + x[1]) / 2); R.append((1.0 if wet else .1) if z.hour == 12 else 0)
            if l == 7 and m in ("icon_seamless", "ukmo_seamless"): T = R = [None] * n
            H[f"temperature_2m_previous_day{l}_{m}"] = T; H[f"precipitation_previous_day{l}_{m}"] = R
    return 200, json.dumps({"hourly": H})
BR = """window.CALLS=[];window.PocasarApp=new Proxy({},{get:(t,k)=>(...a)=>{CALLS.push([k,...a]);if(k==='version')return 3;if(k==='fetch')window.fetch(a[1]).then(r=>r.text().then(t=>pocGet(a[0],r.status,t)),()=>pocGet(a[0],0,''));if(k==='notifOk')return true;if(k==='hist')return window.HIST||'{}';if(k==='nativeLog')return 'log';if(k==='latest')setTimeout(()=>pocTag(5),20);if(k==='locate')setTimeout(()=>pocLoc({lat:50.087,lon:14.42,name:'Praha'}),20)}});"""
TLE = ["1 25544U 98067A   26364.51782528  .00016717  00000+0  30074-3 0  9997", "2 25544  51.6325 120.1234 0006703 130.5360 325.0288 15.49815571542714"]
with sync_playwright() as p:
    b = p.chromium.launch()
    x = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1.5, timezone_id="Europe/Prague", locale="cs-CZ")
    st = {"ok": True, "tag": "apk-3", "code": 200, "gh": 200, "n": 0}
    def r(route):
        u = route.request.url
        if not st["ok"]: return route.abort()
        H = {"Access-Control-Allow-Origin": "*"}
        if "/v1/forecast" in u and "previous-runs" not in u:
            # porovnání zdrojů (bez current=) se počítá zvlášť: v zimě si ho úvod stahuje sám kvůli „sníh, nebo déšť“
            if "current=" not in u: st["cv"] = st.get("cv", 0) + 1; st["curl"] = u
            else: st["n"] += 1; st["url"] = u
            return route.fulfill(json=multi(u) if "&models=" in u else fc(), headers=H, status=st["code"])
        if "opendata.chmi.cz/meteorology/climate" in u or "previous-runs" in u:
            st.setdefault("acc", []).append(u); c, body = (prev if "previous" in u else chmi)(u); return route.fulfill(status=c, body=body, headers=H)
        if "/v1/search" in u: return route.fulfill(json={"results": [{"name": "Zlín", "latitude": 49.22, "longitude": 17.66, "admin1": "Zlínský kraj", "country": "Česko"}]}, headers=H)
        if "wheretheiss.at" in u or "celestrak.org" in u:
            st["iss"] = st.get("iss", []) + [u.split("/")[2]]; ok = st.get("issok", "")
            if ok not in u or not ok: return route.fulfill(status=503, body="", headers=H)
            return route.fulfill(json={"name": "iss", "id": "25544", "header": "ISS (ZARYA)", "line1": TLE[0], "line2": TLE[1]}, headers=H) if "wheretheiss" in u else route.fulfill(body="ISS (ZARYA)\r\n" + "\r\n".join(TLE) + "\r\n", headers=H)
        if "swpc.noaa.gov" in u: return route.fulfill(json=[{"time_tag": dt.datetime.fromtimestamp(MID + k*10800, UT).strftime("%Y-%m-%dT%H:%M:%S"), "kp": 6.67 if k == st.get("kp", -1) else 1.67, "observed": "predicted"} for k in range(32)], headers=H)
        if "api.github.com" in u: return route.fulfill(status=st["gh"], json={"tag_name": st["tag"], "assets": [{"name": "pocasar.apk", "size": 2200000, "browser_download_url": "https://github.com/Darkwest21/pocasar/releases/download/apk-4/pocasar.apk"}]}, headers=H)
        return route.continue_()
    x.route(re.compile("^https:"), r)
    # výpočty oblohy se pustí až ve svém oddílu; do té doby se ověřuje, že appka běží i bez nich
    x.route(re.compile("^http://app/"), lambda q: q.fulfill(status=404) if "astronomy" in q.request.url and not st.get("sky") else q.fulfill(path=ROOT / q.request.url.split("/")[-1]))
    x.add_init_script(BR)
    g = x.new_page(); errs = []
    g.on("pageerror", lambda e: errs.append(str(e) + (e.stack or "")[:900]))
    g.clock.install(time=NOW); 
    def shot(n):
        if OUT: g.screenshot(path=OUT / f"{n}.png")
    T = lambda s="#app": g.inner_text(s)
    g.goto("http://app/index.html"); assert "Kde chceš počasí" in T(); shot("0-start")
    # ručně zadané město
    g.fill("#q", "zlin"); g.press("#q", "Enter"); g.click("text=Zlínský kraj"); g.wait_for_selector(".t")
    assert T(".t") == "0°", T(".t"); assert "Pocitově −5°" in T(); assert "Polojasno" in T() and "Nárazy 23 km/h" in T()
    # 22:30 -> za hodinu 23:30 -> hodina 23–24 -> hodnota s časem 24:00 = index 24
    assert T(".rain b").replace("\u00a0", " ") == "24 %", T(".rain b")
    assert T(".hrs div >> nth=0").split()[0] == "Teď" and T(".hrs div >> nth=1").split()[0] == "23:00" and T(".hrs div >> nth=1").split()[-4:] == ["24", "%", "12", "mm"] and T(".hrs div >> nth=2").split()[0] == "Úterý" and g.locator(".hrs div").count() == 2 + 6 * 24
    d = " ".join(T(".days").split()); assert " Dnes 21. 12." in d and "Út 22. 12." in d and "Po " not in d and "Ne 27. 12." in d and "–" in d, d
    # "Teď" ukazuje totéž co velká teplota nahoře
    assert T(".hrs div >> nth=0 >> b") == T(".t") and g.get_attribute(".hrs div >> nth=0 >> use", "href") == "#i-partn"
    # hodiny jedou přes půlnoc a den se mění podle posunu
    DN = {"Po": "Pondělí", "Út": "Úterý", "St": "Středa", "Čt": "Čtvrtek", "Pá": "Pátek", "So": "Sobota", "Ne": "Neděle"}; ROW = lambda: (lambda q: DN.get(q, q))(T(".days [aria-pressed=true]").split()[0])
    settle = lambda: g.wait_for_timeout(1900)  # posun k vzdálenému dni chvíli trvá
    settle(); scroll = lambda n: (g.evaluate("n=>{const y=document.querySelector('.hrs'),h=y.firstElementChild,q=new Touch({identifier:1,target:h,clientX:9,clientY:9});h.dispatchEvent(new TouchEvent('touchstart',{bubbles:true,touches:[q]}));y.scrollLeft=n*y.firstElementChild.offsetWidth}", n), g.wait_for_timeout(80))
    for n, day in ((0, "Dnes"), (1, "Dnes"), (2, "Úterý"), (25, "Úterý"), (26, "Středa"), (100, "Sobota"), (1, "Dnes")):
        scroll(n); assert ROW() == day and T(".dayc h2").startswith(day), (n, day, ROW(), T(".dayc h2"))
    g.click(".days >> text=St 2"); assert ROW() == "Středa" and "Středa 23. 12." in T(".dn"); settle()
    assert ROW() == "Středa" and g.evaluate("(()=>{const y=document.querySelector('.hrs');return Math.round(y.scrollLeft/y.firstElementChild.offsetWidth)})()") == 26
    g.evaluate("draw()"); g.wait_for_timeout(50); assert ROW() == "Středa" and g.evaluate("document.querySelector('.hrs').scrollLeft") > 500
    g.click(".days >> text=Pá 2"); scroll(24); g.wait_for_timeout(300); assert ROW() == "Úterý" and T(".dayc h2").startswith("Úterý"), ROW(); shot("50-midnight"); scroll(26); settle()
    g.click("[aria-label='Další den']"); assert "Čtvrtek 24. 12." in T(".dn")
    for _ in range(3): g.click("[aria-label='Další den']")
    assert "Neděle" in T(".dn") and g.is_disabled("[aria-label='Další den']")
    settle(); assert ROW() == "Neděle", (ROW(), g.evaluate("(()=>{const y=document.querySelector('.hrs');return[y.scrollLeft,y.scrollWidth,y.clientWidth,dayX('2026-12-27'),dsel,y.children.length]})()"))
    assert g.evaluate("pocBack()") is True and "Dnes" in T(".dn") and g.is_disabled("[aria-label='Předchozí den']"); settle(); assert ROW() == "Dnes" and g.evaluate("document.querySelector('.hrs').scrollLeft") == 0
    assert "začnu ukazovat zítra" in T(".chg"); g.click(".chg"); assert "jen dnešní předpověď" in T(); g.evaluate("pocBack()")
    # vývoj: dřívější předpovědi z appky i z widgetu
    g.evaluate("""(()=>{const h=S.hist['49.22,17.66'];h['2026-12-23']['2026-12-20']=[2,-4,60];h['2026-12-23']['2026-12-19']=[6,0,70];h['2026-12-24']['2026-12-20']=[1,-5,0];h['2026-12-25']['2026-12-18']=[7,0,95];
      window.HIST=JSON.stringify({'49.22,17.66':{'2026-12-26':{'2026-12-20':'-10.0;-15.0;'},'2026-12-22':{'2026-12-20':'3;-1;10'},'2026-12-23':{'2026-12-20':'99;99;99'}},'1,1':{'2026-12-26':{'2026-12-20':'1;1;1'}}});histNative();draw()})()""")
    m = lambda d: g.inner_text(f".days button:has-text('{d[:2]} 2') .mk").replace("\u00a0", " ")
    assert (m("Úterý"), m("Středa"), m("Čtvrtek"), m("Pátek"), m("Sobota"), m("Neděle")) == ("▲ 20 %", "▼ 55 %", "", "▼ 4°", "", ""), [m(x) for x in ("Úterý","Středa","Čtvrtek","Pátek","Sobota","Neděle")]
    assert g.evaluate("!S.hist['1,1']")
    g.click(".days >> text=St 2"); assert T(".chg").replace("\u00a0", " ").strip() == "Včera to vypadalo na 60 %, teď 5 %"; shot("30-day")
    g.click(".chg"); tx = T().replace("\u00a0", " "); assert "zlepšuje: srážky z 70 na 5 %, o 4° chladněji" in tx and "spíš málo" in tx and g.locator(".gr").count() == 2, tx; shot("31-vyvoj")
    g.click("[aria-label='Další den']"); assert "Předpověď drží" in T() and "zatím nevím" in T(); g.click("[aria-label='Další den']"); assert "o 4° chladněji" in T() or "mění" in T()
    g.evaluate("pocBack();pocBack()")
    shot("1-home")
    c = g.evaluate("CALLS.filter(c=>c[0]==='saved')"); assert c and c[-1][1:3] == ["49.22", "17.66"] and json.loads(c[-1][3])["hourly"]
    # poloha
    g.click(".place"); g.click("text=Použít moji polohu"); g.wait_for_timeout(100); g.clock.run_for(100); g.wait_for_selector(".nn >> text=Praha"); g.wait_for_selector(".t")
    # víc míst: přepínání nestahuje znovu, widget drží hvězdičku
    SEL = lambda: g.inner_text(".nn").strip()
    LAST = lambda: g.evaluate("CALLS.filter(c=>c[0]==='saved').pop().slice(1,3).join()")
    assert SEL() == "Praha" and LAST() == "49.22,17.66" and st["n"] == 2, (SEL(), LAST(), st)
    shot("9-places-home")
    for _ in range(20): g.click("[aria-label='Další místo']"); g.click("[aria-label='Předchozí místo']")
    SW = "([a,b,q])=>{const e=document.querySelector(q),t=x=>new Touch({identifier:1,target:e,clientX:x,clientY:300});e.dispatchEvent(new TouchEvent('touchstart',{bubbles:true,touches:[t(a)],changedTouches:[t(a)]}));e.dispatchEvent(new TouchEvent('touchend',{bubbles:true,touches:[],changedTouches:[t(b)]}))}"
    g.evaluate(SW, [100, 300, ".hero"]); assert SEL() == "Praha"  # přejetí prstem místo nemění
    g.evaluate(SW, [300, 100, ".hero"]); assert SEL() == "Praha"
    # brzda: divoké klepání na obnovit
    for _ in range(15): g.click(".foot")
    # šipky míst: dost velké a klepnutí je vidět
    for lab in ("Předchozí místo", "Další místo"):
        bb = g.locator(f"[aria-label='{lab}']").bounding_box(); assert bb["width"] >= 56 and bb["height"] >= 56, bb
    a = SEL(); g.click("[aria-label='Další místo']"); assert SEL() != a and g.locator(".hit").count() == 1 and g.locator(".hero.inR").count() == 1 and g.evaluate("CALLS.some(c=>c[0]==='tap')")
    g.clock.run_for(400); assert g.locator(".hit").count() == 0; shot("40-arrows"); g.click("[aria-label='Předchozí místo']"); assert SEL() == a and g.locator(".hero.inL").count() == 1
    assert st["n"] == 2 and "znovu za" in T(".foot"), st
    g.clock.run_for(61000); g.wait_for_timeout(50); assert "obnovit" in T(".foot"); g.click(".foot"); g.wait_for_timeout(100); assert st["n"] == 3, st
    # správa míst
    g.click(".pn"); shot("10-places"); g.click("[aria-label='Pro widget a ráno: Praha']"); assert LAST() == "50.09,14.42", LAST()
    g.click("[aria-label='Smazat Zlín']"); assert g.locator(".nm").count() == 1 and g.locator("[aria-label^=Smazat]").count() == 0
    # poloha o kousek vedle nic nestahuje, o kus dál ano
    n = st["n"]; g.evaluate("pocLoc({lat:50.095,lon:14.43,name:'Praha'})"); g.wait_for_timeout(80); assert st["n"] == n
    g.evaluate("pocLoc({lat:50.4,lon:14.42,name:'Kralupy'})"); g.wait_for_timeout(120); assert st["n"] == n + 1 and LAST() == "50.4,14.42"
    g.evaluate("pocLoc({lat:50.087,lon:14.42,name:'Praha'})"); g.wait_for_timeout(120)
    # poloha: název a čas; jiná obec do 3 km změní název bez stahování; starší poloha novější nepřepíše
    SUB = lambda: T(".lsub").replace("\u00a0", " "); LOC = lambda o: (g.evaluate("o=>pocLoc({...o,at:Date.now()-(o.age||0)*60000})", o), g.wait_for_timeout(100))
    g.evaluate("go('home')"); n = st["n"]; LOC({"lat": 50.09, "lon": 14.43, "name": "Troja"}); assert "Troja" in T(".bar") and re.fullmatch(r"poloha z \d+:\d\d", SUB()) and st["n"] == n, SUB(); shot("90-poloha")
    assert g.evaluate("CALLS.filter(c=>c[0]==='placeName').pop()[1]") == "Troja"
    LOC({"lat": 49.0, "lon": 14.0, "name": "Staré", "age": 90}); assert "Troja" in T(".bar") and st["n"] == n
    g.evaluate("locQ=Date.now();draw()"); assert SUB() == "hledám polohu…"; g.evaluate("pocLoc({err:'x'})"); assert "poloha z" in SUB()
    # telefon název nezná: nejbližší stanice; mimo Česko aspoň souřadnice
    LOC({"lat": 50.2, "lon": 14.5, "name": ""}); g.wait_for_selector("text=Praha test"); assert "asi 11 km odsud z" in SUB(), SUB()
    LOC({"lat": 46.48, "lon": 30.73, "name": ""}); assert "Moje poloha" in T(".bar") and "46,48° s., 30,73° v. z" in SUB(), SUB(); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth")
    LOC({"lat": 50.087, "lon": 14.42, "name": "Praha"}); assert "near" not in g.evaluate("JSON.stringify(P())")
    # překreslení během držení prstu počká a klepnutí se neztratí; vykreslení znovu nepřevádí časy
    g.evaluate("addPlace(41,10,'T',false);draw()"); q0 = SEL(); bb = g.locator("[aria-label='Další místo']").bounding_box(); g.mouse.move(bb["x"] + 20, bb["y"] + 20); g.mouse.down()
    g.evaluate("window.OLD=document.querySelector('.pl');redraw()"); assert g.evaluate("OLD.isConnected"); g.mouse.up(); assert SEL() != q0 and g.evaluate("!held"); g.click("[aria-label='Předchozí místo']")
    assert g.evaluate("(()=>{draw();let n=0;const o=Intl.DateTimeFormat;Intl.DateTimeFormat=function(...a){n++;return new o(...a)};draw();Intl.DateTimeFormat=o;return n})()") == 0
    g.evaluate("delPlace(S.places.findIndex(p=>p.name==='T'))")
    # množství: hodina bere hodnotu z k+1, nula a setiny se neukazují, starší data bez množství nevadí
    PR = fc()["hourly"]["precipitation"]; DS = [f"{round(sum(PR[d*24+1:d*24+25]))} mm" for d in range(7)]
    HM = lambda: [t.replace("\u00a0", " ") for t in g.evaluate("[...document.querySelectorAll('.hrs .mm')].slice(0,5).map(e=>e.textContent)")]
    g.evaluate("go('home')"); assert HM() == ["1,3 mm", "12 mm", "", "", "0,2 mm"], HM(); assert g.evaluate("[...document.querySelectorAll('.days .mm')].map(e=>e.textContent.replace('\\u00a0',' ')).join('|')") == "|".join(DS), DS
    assert g.evaluate("(()=>{const b=blend({hourly:{time:[0],precipitation_best_match:[9],precipitation_a:[1],precipitation_b:[2]},daily:{time:[0]}},['a','b']);return[b.hourly.precipitation[0]].join()})()") == "1.5"
    assert g.evaluate("(()=>{const j=JSON.parse(JSON.stringify(C(P()).data));delete j.hourly.precipitation;const v=view(j,Date.now()/1000);return v.hours.every(h=>h.mm==='')&&v.days.every(d=>d.mm==='')})()"); assert "precipitation," in st["url"]; assert g.evaluate("[mmT(0,49),mmT(0,50),mmT(.04,90),mmT(.05,0),mmT(9.96,0),mmT(null,99)].join('|').replaceAll('\\u00a0',' ')") == "|0 mm|0 mm|0,1 mm|10 mm|"
    assert g.evaluate("Math.max(...[...document.querySelectorAll('.days button')].map(b=>b.offsetHeight))") <= 46; shot("94-mm")
    # obloha: Měsíc, zatmění, roje a polární záře; čísla nezávisle ověřená (NASA, astro.cz, eclipseando.com)
    st["sky"] = True; assert g.locator(".skl,.sunr").count() == 0; g.add_script_tag(url="http://app/astronomy.js"); g.wait_for_function("window.Astronomy"); g.evaluate("skyPush();go('home')"); N = lambda t: t.replace("\u00a0", " ")
    o = g.evaluate("""()=>{const p={lat:49.71,lon:14.9,name:'V'},w=Date.now,at=(s,f)=>{const t=Date.parse(s);Date.now=()=>t;try{return f()}finally{Date.now=w}};
      return{e:at('2026-12-28T17:15:00Z',()=>skyEv(p).map(e=>e.d+' '+e.ti+' | '+e.tx)),m:at('2026-12-28T17:15:00Z',()=>{const m=moonOf(p);return[Math.round(m.f*100),m.wax,m.qt,tDay(m.full),m.sup,tHM(m.rise),tHM(m.set)]}),q:at('2027-01-22T10:00:00Z',()=>[moonOf(p).qt,skyLine(p)]),
       l:['2027-07-27T10:00Z','2027-08-01T10:00Z','2027-08-02T06:00Z','2027-08-12T18:00Z','2026-12-28T17:15Z','2027-01-07T12:00Z','2028-12-31T10:00Z'].map(s=>at(s,()=>skyLine(p).replace(/<[^>]+>/g,''))),need:[kpNeed(p),kpNeed({lat:69.6,lon:18.9}),kpNeed({lat:-10,lon:0})],od:at('2026-12-28T17:15:00Z',()=>skyEv({lat:46.48,lon:30.73}).length),
       w:[[90,0],[-90,0],[0,179.99],[-54.8,-68.3],[69.6,18.9]].map(([lat,lon])=>{const q={lat,lon,name:'x'};moonOf(q);auro(q);return skyEv(q).length})}}""")
    E = [N(x) for x in o["e"]]; print("\n".join(E))
    assert E[0].startswith("2027-01-04 Kvadrantidy") and E[1].startswith("2027-01-22 Superúplněk") and any(x == "2027-08-02 Zatmění Slunce | Částečné, zakryje 43 %. Od 10:14 do 12:18, nejvíc v 11:15. Jen s ochrannými brýlemi." for x in E) and any(x.startswith("2027-08-13 Perseidy") for x in E), E
    assert any(x.startswith("2028-01-12 Zatmění Měsíce | Částečné, zakryje 3 %") for x in E), E; assert o["m"] == [72, False, -1, "2027-01-22", True, "22:05", "10:56"], o["m"]; assert o["q"][0] == 2 and "Dnes superúplněk" in o["q"][1]
    assert [N(x) for x in o["l"]] == ["Zatmění Slunce 2. 8.", "Zítra zatmění Slunce", "Dnes zatmění Slunce", "Dnes v noci Perseidy", "Měsíc 72 %, ubývá", "Dnes nov", "Dnes zatmění Měsíce"], o["l"]
    assert round(o["need"][0]) == 7 and o["need"][1] <= 2 and o["need"][2] > 9.4 and o["od"] > 3, o["need"]
    # každý den dva roky dopředu: roj, který má přijít, nesmí ze seznamu vypadnout ani se zdvojit
    miss = g.evaluate("""()=>{const w=Date.now,o=[];for(let i=0;i<730;i+=1){const t=Date.parse('2026-12-28T11:00Z')+i*864e5;Date.now=()=>t;const m=skyEv({lat:49.71,lon:14.9}).filter(e=>e.met);if(m.length!==5||new Set(m.map(e=>e.ti)).size!==5||m.some(e=>e.t0>t+367*864e5))o.push(new Date(t).toISOString()+' '+m.map(e=>e.ti+e.d))}Date.now=w;return o}"""); assert not miss, miss[:3]
    sk = json.loads(g.evaluate("CALLS.filter(c=>c[0]==='sky').pop()[1]")); assert round(sk["need"]) == 7 and len(sk["ev"]) >= 2 and all(e["a"] < e["b"] and "atmění" in e["t"] for e in sk["ev"])
    assert g.locator(".skl.sig").count() == 0 and "Měsíc" in T(".skl"); shot("95-mesic"); g.click(".skl"); g.wait_for_function("KP.at>0"); assert "Obloha" in T("h1") and "Polární" not in T() and "záře" not in T() and "Co tě čeká" in T(), T(); shot("96-obloha")
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    st["kp"] = 8; g.evaluate("KP.at=0;KP.try=0;kpLoad()"); g.wait_for_function("document.body.innerText.includes('možná')"); assert "Polární záře dnes v noci" in T() and "Síla 7 z 9. Tady bývá vidět od 7." in N(T()) and "Má být jasno" in T() and "NOAA" in T(), T(); shot("96b-zare")
    assert g.evaluate("(()=>{const o=KP.r,f=(d,k)=>{KP.r=o.map(([t])=>[t,t>Date.now()+d*DAY?k:1]);draw();return $('#app').innerText.includes('Polární')};const r=[f(0,5.67),f(0,5.33),f(1.2,6),f(9,9)].join();KP.r=o;draw();return r})()") == "true,false,true,false"; g.evaluate("pocBack()"); assert g.locator(".skl.sig").count() == 1 and "Možná polární záře" in T(".skl"); shot("97-zare")
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); g.evaluate("draw()"); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.skl').getBoundingClientRect().top>=document.querySelector('.hero>svg').getBoundingClientRect().bottom-16"), w
    st["kp"] = -1; g.evaluate("KP.at=0;KP.try=0;kpLoad()"); g.wait_for_function("!document.querySelector('.skl.sig')")
    assert g.evaluate("(()=>{const a=window.Astronomy;window.Astronomy=undefined;draw();const h=!!document.querySelector('.t')&&!document.querySelector('.skl');go('sky');const t=$('#app').innerText.includes('nenačetly');window.Astronomy=a;go('home');return h&&t})()")
    # další zajímavosti; časy a vzdálenosti nezávisle ověřené (PyEphem)
    X = g.evaluate("""()=>{const w=Date.now,p={lat:49.71,lon:14.9,name:'V'},at=(s,f)=>{Date.now=()=>Date.parse(s);try{return f()}finally{Date.now=w}},ls=(q)=>skyList(q).map(e=>e.d+' '+e.ti+' | '+e.tx);S.cache[key(p)]={data:{timezone:'Europe/Prague'}};const o={};
      for(const s of['2026-12-30T12:45Z','2027-04-01T12:00Z','2027-06-20T12:00Z','2027-10-01T12:00Z'])o[s]=at(s,()=>ls(p));
      const far=[];for(let d=0;d<730;d+=9){const t=Date.parse('2026-12-30T11:00Z')+d*864e5;const l=at(new Date(t).toISOString(),()=>skyList(p));if(l.length<4||l.length>16||l.some(e=>!(e.t0<t+92*864e5||e.vel)||!(e.t1>t)||/NaN|undefined|Invalid/.test(e.tx+e.d)))far.push(new Date(t).toISOString()+' '+l.length)}
      const N=Date.parse('2027-04-07T06:00Z'),h=(f)=>{const r={time:[],weather_code:[],temperature_2m:[],precipitation_probability:[],precipitation:[],cloud_cover:[],is_day:[]};for(let k=0;k<96;k++){const l=(k+8)%24;r.time.push(N/1000+k*3600);r.is_day.push(+(l>6&&l<20));const x={weather_code:2,temperature_2m:8,precipitation_probability:5,precipitation:0,cloud_cover:50,...f(k)};for(const q in x)r[q].push(x[q])}return r},nat=f=>{S.cache[key(p)]={data:{timezone:'Europe/Prague',hourly:h(f)}};return at('2027-04-07T06:00Z',()=>skyNat(p).map(e=>e.d+' '+e.ti+' | '+e.tx))};
      const rain=k=>k===9?{precipitation_probability:70,precipitation:1}:{},r=[nat(rain),nat(k=>({...rain(k),cloud_cover:100})),nat(k=>({...rain(k),cloud_cover:null})),nat(k=>k===20||k===21?{precipitation_probability:90,precipitation:1}:{}),nat(k=>({...rain(k),temperature_2m:0})),
        nat(k=>k>43&&k<50?{weather_code:48,temperature_2m:-3}:{}),nat(k=>k>19&&k<25?{weather_code:45}:{}),nat(()=>({cloud_cover:5})),nat(()=>({}))];
      delete S.cache[key(p)];return{o,far,r,w:[[90,0],[-90,0],[0,179.99],[-54.8,-68.3],[69.6,18.9]].map(([lat,lon])=>at('2026-12-30T12:45Z',()=>skyList({lat,lon,name:'x'}).length))}}""")
    has = lambda k, *a: all(any(N(x).startswith(t) or t in N(x) for x in X["o"][k]) for t in a)
    assert has("2026-12-30T12:45Z", "2027-01-03 Slunce nejblíž", "2027-01-03 Venuše jako jitřenka", "2027-01-04 Kvadrantidy", "2027-01-22 Superúplněk", "2027-01-24 Měsíc u Jupiteru", "2027-02-03 Merkur", "2027-02-11 Jupiter", "2027-02-19 Mars", "2027-03-20 Začíná jaro", "21:24", "2027-03-28 Začíná letní čas", "2027-08-02 Zatmění Slunce"), X["o"]
    assert not has("2026-12-30T12:45Z", "Lyridy") and not has("2026-12-30T12:45Z", "2028-01-12") and has("2027-06-20T12:00Z", "Noční svítící oblaka", "Nejdelší den v roce") and has("2027-10-01T12:00Z", "2027-10-31 Končí letní čas", "Leonidy", "Saturn", "Ursidy"), X["o"]
    assert not X["far"], X["far"][:4]; assert min(X["w"]) >= 3, X["w"]
    R = [[N(x) for x in q] for q in X["r"]]; assert R[0] == ["2027-04-07 Šance na duhu | Mezi 16:00 a 17:00 přeháňka a do toho slunce. Koukej na severovýchod, zády ke Slunci."] and R[1] == R[2] == R[3] == R[4] == R[8] == [], R
    assert len(R[5]) == 1 and "jinovatka" in R[5][0] and len(R[6]) == 1 and " Mlha |" in R[6][0] and len(R[7]) == 1 and "Dobrá noc na hvězdy" in R[7][0], R
    # přelety ISS: dráha proti knihovně sgp4, výška a směr ověřené ve Skyfieldu
    assert st.get("iss") == ["api.wheretheiss.at", "celestrak.org"], st.get("iss"); LD = lambda: g.evaluate("(async()=>{ISS.at=0;ISS.try=0;ISS.l=null;await issLoad();const n=ISS.l&&ISS.l.length;await issLoad();return n})()")
    for ok, q in (("wheretheiss.at", 1), ("celestrak.org", 2)): st.update(iss=[], issok=ok); assert LD() == 2 and len(st["iss"]) == q and g.evaluate("JSON.parse(localStorage.iss).l") == TLE, (ok, st["iss"])
    t0 = TLE[0]; TLE[0] = t0[:-1] + "1"; assert LD() is None; TLE[0] = t0; st["issok"] = ""; assert LD() is None
    I = g.evaluate("""([l,ref])=>{const f=sgp4(l),e=Math.max(...ref.map(([t,...r])=>Math.hypot(...f(t).map((x,i)=>x-r[i])))),w=Date.now,p={lat:49.71,lon:14.9,name:'V'};S.cache[key(p)]={data:{timezone:'Europe/Prague'}};ISS.l=l;
      const at=s=>{Date.now=()=>Date.parse(s);try{return skyList(p).filter(e=>e.iss).map(e=>e.d+' '+e.tx)}finally{Date.now=w}},r=[at('2026-12-30T13:00Z'),at('2027-01-09T12:00Z'),at('2026-12-20T12:00Z')];ISS.l=null;delete S.cache[key(p)];return{e,r}}""", [TLE, [[1798633540000, -3299.48, -2669.35, 5293.29], [1798800000000, -4579.83, 2743.34, 4195.22], [1799065540000, 3653.74, 2927.13, -4935.87]]])
    assert I["e"] < .02 and I["r"][1:] == [[], []] and len(I["r"][0]) == 1 and N(I["r"][0][0]).startswith("2026-12-31 Od 6:22 do 6:27, objeví se na západě, nejvýš bude na severu.") and "Další: pá 5:36, pá 7:09, so 6:22." in N(I["r"][0][0]), I
    # déšť × sníh × ledovka: druh srážek, centimetry, řádek v kartě a hlasování zdrojů
    assert g.evaluate("[ptype(.7,1,71,-2),ptype(0,1,61,3),ptype(0,1,61,0),ptype(0,.5,66,1),ptype(null,0,3,-3),ptype(null,0,3,5),ptype(undefined,1,73,0),ptype(.1,2,61,2)].join('')") == "sriisrsr"
    W = g.evaluate("""()=>{const t0=Math.floor(Date.now()/36e5)*3600,p={lat:49.71,lon:14.9,name:'V'},K=key(p),n=48,A=f=>[...Array(n)].map((_,k)=>f(k)),old=S.cache[K];
      const h={time:A(k=>t0+k*3600),temperature_2m:A(()=>-1),precipitation_probability:A(k=>k>=4&&k<7?80:0),precipitation:A(k=>k>=4&&k<7?1:0),snowfall:A(k=>k>=4&&k<7?.7:0),weather_code:A(k=>k>=4&&k<7?73:3),is_day:A(()=>0)};
      const data={utc_offset_seconds:3600,timezone:'Europe/Prague',current:{time:t0,temperature_2m:-1,weather_code:3,is_day:0},hourly:h,daily:{time:[t0-t0%86400-3600],weather_code:[73],temperature_2m_max:[0],temperature_2m_min:[-3],precipitation_probability_max:[80]}};
      S.cache[K]={at:Date.now(),data};const txt=()=>{const d=document.createElement('div');d.innerHTML=coldLine(p);return d.textContent.replace(/\u00a0/g,' ')};const out=[];VT[K]=Date.now();delete CM.f[K];
      const v=view(data,Date.now()/1000);out.push(v.hours[3].mm.replace(/\u00a0/g,' ')+' '+v.hours[3].k,txt());
      const src=rain=>({mm:h.precipitation,cm:rain?A(()=>0):h.snowfall,c:A(()=>rain?61:73)}),F=r=>({at:Date.now(),h:{t:h.time,v:A(()=>[[],A(()=>rain_t(r))]).slice(0,7),x:[0,1,2,3,4,5,6].map(i=>src(i&&i<=r))},d:[]}),rain_t=r=>r?2:-1;
      for(const r of[1,5,3]){CM.f[K]=F(r);out.push(txt())}h.weather_code=A(()=>66);h.snowfall=A(()=>0);delete CM.f[K];out.push(txt());h.temperature_2m=A(()=>12);h.weather_code=A(()=>61);out.push(txt());
      delete CM.f[K];if(old)S.cache[K]=old;else delete S.cache[K];return out}""")
    assert W[0] == "0,7 cm snow" and re.fullmatch(r"Od \d+:00 spíš sníh, asi 2,1 cm", W[1]) and "shodne se 5 z 6 zdrojů" in W[2] and "spíš sníh" in W[2] and "spíš déšť" in W[3] and "5 z 6" in W[3] and "déšť nebo sníh" in W[4] and "zdroje 3 : 3" in W[4] and "spíš déšť" in W[5] and "ledovku" in W[5] and W[6] == "", W
    # sluníčko: nejkratší/nejdelší den, dobré zprávy, řádek na úvodu
    S_ = g.evaluate("""()=>{const t0=Math.floor(Date.now()/36e5)*3600,p={lat:49.71,lon:14.9,name:'V'},K=key(p),old=S.cache[K],n=240,A=f=>[...Array(n)].map((_,k)=>f(k)),out={};
      const day0=Date.parse(tDay(Date.now(),'Europe/Prague')+'T00:00Z')/1000-3600;
      const mk=su=>({utc_offset_seconds:3600,timezone:'Europe/Prague',current:{time:t0,temperature_2m:1,weather_code:3,is_day:0},hourly:{time:A(k=>t0+k*3600),temperature_2m:A(()=>1),precipitation_probability:A(()=>5),precipitation:A(()=>0),weather_code:A(()=>1),is_day:A(()=>1),cloud_cover:A(k=>k>=30&&k<34?10:90)},
        daily:{time:[0,1,2,3,4,5,6,7].map(i=>day0+i*86400),weather_code:Array(8).fill(1),temperature_2m_max:[0,1,2,6,1,1,1,1],temperature_2m_min:Array(8).fill(-3),precipitation_probability_max:Array(8).fill(5),sunshine_duration:su}});
      const run=su=>{S.cache[K]={at:Date.now(),data:mk(su)};const v=view(S.cache[K].data,Date.now()/1000),d=document.createElement('div');d.innerHTML=sunnyL(p,v);return{line:d.textContent,good:sunGood(p).map(x=>x.join(': ')).join(' | ').replace(/\u00a0/g,' ')}};
      out.a=run([0,3600,7200,21600,0,0,0,0]);out.b=run(Array(8).fill(600));out.c=run(undefined);
      out.sol=skyList(p).filter(e=>/Nej(kratší|delší) den/.test(e.ti)).map(e=>e.d+' '+e.ti+' '+e.tx.replace(/\u00a0/g,' '));
      if(old)S.cache[K]=old;else delete S.cache[K];return out}""")
    assert N(S_["a"]["line"]).startswith("Nejvíc slunce") and "asi 6 h" in N(S_["a"]["line"]) and S_["b"]["line"] == S_["c"]["line"] == "", S_
    assert all(t in N(S_["a"]["good"]) for t in ("Nejbližší jasno: ", "Nejvíc slunce: ", "Za týden: Dohromady asi 9 hodin", "Oteplí se: ", "Sucho: ", "Den se prodlužuje: ", "Delší večery: ", "po 17:00")) and "Nejvíc slunce" not in N(S_["c"]["good"]), S_
    assert len(S_["sol"]) == 2 and N(S_["sol"][0]).startswith("2026-12-21 Nejkratší den v roce Světlo 8 h") and N(S_["sol"][1]).startswith("2027-06-21 Nejdelší den v roce Světlo 16 h"), S_
    # Slunce: časy proti nezávislému výpočtu (NOAA vzorec), místo v hodinách, posouvání dnů i se vloženými políčky
    import math
    def noaa(d, lat, lon, up):
        n = (d - dt.date(2000, 1, 1)).days + .5 + .0008 - lon/360; rad = math.radians; t = n
        for _ in range(3):
            M = (357.5291 + .98560028*t) % 360; C = 1.9148*math.sin(rad(M)) + .02*math.sin(rad(2*M)) + .0003*math.sin(rad(3*M)); lam = (M + C + 180 + 102.9372) % 360
            tr = n - .5 + .0053*math.sin(rad(M)) - .0069*math.sin(rad(2*lam)); dec = math.asin(math.sin(rad(lam))*math.sin(rad(23.4397)))
            w = math.degrees(math.acos((math.sin(rad(-.833)) - math.sin(rad(lat))*math.sin(dec))/(math.cos(rad(lat))*math.cos(dec)))); t = tr + (-w if up else w)/360
        return (t + .5) * 86400 + 946684800 - 86400*.5 + 43200
    for d in (dt.date(2026, 12, 29), dt.date(2027, 3, 28), dt.date(2027, 6, 21), dt.date(2027, 10, 31)):
        R, W = g.evaluate("d=>{const x=sunDay({lat:49.71,lon:14.9},d);return[x.R/1000,x.W/1000]}", d.isoformat())
        assert abs(R - noaa(d, 49.71, 14.9, 1)) < 150 and abs(W - noaa(d, 49.71, 14.9, 0)) < 150, (d, R - noaa(d, 49.71, 14.9, 1), W - noaa(d, 49.71, 14.9, 0))
    assert g.evaluate("(()=>{const x=sunDay({lat:49.71,lon:14.9},'2026-12-29');return[x.R,x.W,x.a,x.b].map(t=>tHM(t,'Europe/Prague')).join()})()") == "7:57,16:07,7:19,16:45"
    assert g.evaluate("(()=>{const a=sunDay({lat:78.2,lon:15.6},'2026-12-21'),b=sunDay({lat:78.2,lon:15.6},'2027-06-21');return !a.R&&!a.W&&!a.up&&!b.R&&!b.W&&b.up&&sunCard({lat:78.2,lon:15.6}).includes('Dnes nevyjde')})()")
    g.evaluate("go('home')"); SR = lambda: T(".sunr").split(); assert re.fullmatch(r"\d+:\d\d \d+:\d\d", " ".join(SR())) and SR() == g.evaluate("(()=>{const x=sunDay(P(),tDay(Date.now(),tzOf(P())));return[x.R,x.W].map(t=>tHM(t,tzOf(P())))})()"), SR(); assert g.locator(".hrs .sun").count() == 0
    # Měsíc a Slunce v jedné řadě, i s nejdelší hláškou se nepřekryjí (úzký displej smí zalomit)
    for w in (320, 360, 411):
        g.set_viewport_size({"width": w, "height": 844})
        for t in ("Měsíc 63 %, ubývá", "Dnes v noci Kvadrantidy"):
            q = g.evaluate("t=>{draw();document.querySelector('.skl span').textContent=t;const[a,b,h]=['.skl','.sunr','.hero'].map(s=>document.querySelector(s).getBoundingClientRect());return{same:Math.abs(a.top-b.top)<2,free:a.right<=b.left||a.bottom<=b.top,fit:document.documentElement.scrollWidth<=innerWidth}}", t); assert q["free"] and q["fit"] and (q["same"] or w < 400), (w, t, q)
    g.set_viewport_size({"width": 390, "height": 844}); g.evaluate("draw()"); shot("9b-slunce"); g.click(".sunr"); assert "Obloha" in T("h1"); g.evaluate("pocBack()")
    bad = g.evaluate("(()=>{const y=document.querySelector('.hrs'),w=y.firstElementChild.offsetWidth,o=[];if([...y.children].some(e=>e.offsetWidth!==w))o.push('šířka');for(let i=0;(i+7)*w<y.scrollWidth;i++){y.scrollLeft=i*w;onHrs(y);const d=y.children[i].dataset.d;if((dsel||y.firstElementChild.dataset.d)!==d)o.push(i)}dsel='';draw();return o})()"); assert not bad, bad[:5]
    g.evaluate("(()=>{const d=view(C(P()).data,Date.now()/1000).days[1].d;pick(d)})()"); g.wait_for_timeout(700); shot("98-slunce"); g.evaluate("dsel='';go('sky')"); assert "vyjde za" in T() or "zapadlo" in T(); shot("99-obloha")
    assert g.evaluate("(()=>{const w=Date.now,t=Date.parse('2026-12-29T12:20:30Z');Date.now=()=>t;try{return sunCard({lat:49.71,lon:14.9})}finally{Date.now=w}})()").count("světlo ještě 2 h 47 min") == 1 and g.evaluate("[hmL(59),hmL(60),hmL(0),hmL(125)].join('|')") == "59 min|1 h|0 min|2 h 5 min"
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    g.evaluate("go('home')")
    # výhled jednou větou
    OL = lambda x, p=None, c=None: g.evaluate("""([x,p,c])=>{const t0=Date.parse('2026-12-27T00:00Z')/1000-3600,n=x.length,j={utc_offset_seconds:3600,timezone:'Europe/Prague',current:{time:t0+36e3,temperature_2m:1,weather_code:3,is_day:1},hourly:{time:[],temperature_2m:[],precipitation_probability:[],weather_code:[],is_day:[]},daily:{time:x.map((_,i)=>t0+i*86400),weather_code:x.map(()=>3),temperature_2m_max:x,temperature_2m_min:x,precipitation_probability_max:p||x.map(()=>20)}};
      if(c)j.hourly.cloud_cover=[];for(let k=0;k<n*24;k++){j.hourly.time.push(t0+k*3600);j.hourly.temperature_2m.push(1);j.hourly.precipitation_probability.push(1);j.hourly.weather_code.push(3);j.hourly.is_day.push(+(k%24>8&&k%24<16));if(c)j.hourly.cloud_cover.push(k%24>8&&k%24<16?c[k/24|0]:50)}
      return outlook(view(j,t0+36e3),j).t}""", [x, p, c])
    V = [7,8,6,7,7,4,4,7,0,-1,2,3,8,7,5]; VP = [63,100,18,8,56,48,18,34,25,16,24,29,27,25,24]  # Vlašim 27. 12. 2026 ze screenshotu
    print(OL(V, VP)); assert OL(V, VP).startswith("Od zítřka") or "4. 1." in OL(V, VP) or "Od úterý" in OL(V, VP), OL(V, VP)
    F = [5] * 14; assert OL(F) == "Příštích 7 dní bez velké změny" == OL([5,5,12,5,5,4,6,5,5,5,5,5,5,5])
    assert OL([2,2,2,2,9,10,10,9,9,9,9,9,9,9]) == "Od čtvrtka oteplení na 10°" and OL([8,1,0,1,0,1,1,1,1,1,1,1,1,1]) == "Od zítřka ochlazení na 1°" and OL([5]*8+[-3]*6) == "Asi od 4. 1. ochlazení na −3°", (OL([2,2,2,2,9,10,10,9,9,9,9,9,9,9]), OL([5]*8+[-3]*6))
    assert OL(F, None, [90]*3+[10]*11) == "Od středy víc slunce" and OL(F, None, [10]*3+[95]*11) == "Od středy víc mraků" and OL(F, [5]*5+[80]*9) == "Od pátku víc srážek" and OL([1]*14, [5]*5+[80]*9) == "Od pátku víc sněhu" and OL(F, [90]*2+[5]*12) == "Od úterý sušší dny"
    assert OL([1]*3+[8]*11, None, [90]*3+[10]*11) == "Od středy oteplení na 8°, víc slunce" and OL([5,6,7]) == "Příštích 7 dní bez velké změny"
    g.evaluate("go('home')"); assert g.locator(".days>.out").count() == 1; print(T(".out")); g.evaluate("scrollTo(0,300)"); shot("9a-vyhled")
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    # lupa: hledání při psaní, náhled bez uložení, hvězdička přidá a odebere
    g.evaluate("go('home')"); PL = lambda: g.evaluate("S.places.map(p=>p.name).join()"); pl0, cur0, w0 = PL(), g.evaluate("P().name"), LAST()
    bx = [g.locator(q).bounding_box()["x"] for q in ("[aria-label='Další místo']" if g.locator(".pl").count() else ".place", "[aria-label='Hledat místo']", "[aria-label='Nastavení']")]; assert bx == sorted(bx); shot("91-lupa")
    g.click("[aria-label='Hledat místo']"); assert g.evaluate("document.activeElement.id") == "q"
    g.keyboard.type("zl"); g.clock.run_for(500); g.wait_for_selector("#fr .nm"); assert g.evaluate("document.activeElement.id") == "q" and g.input_value("#q") == "zl"
    st_ = g.locator("#fr [data-a=fav]").first; assert st_.bounding_box()["x"] > g.locator("#fr .nm").first.bounding_box()["x"] + 150; shot("92-hledani")
    g.evaluate("found=[{name:'Tábor',latitude:49.41,longitude:14.66,admin1:'Jihočeský kraj',country:'Česko'},{name:'Písek',latitude:49.31,longitude:14.15,country:'Česko'}];fm='';frUp()")
    n = st["n"]; g.click("#fr .nm >> text=Tábor"); g.wait_for_timeout(100); g.clock.run_for(100); g.wait_for_selector(".t"); assert st["n"] == n + 1 and T(".pvn h1") == "Tábor" and PL() == pl0 and LAST() == w0; shot("93-nahled")
    assert g.locator(".chg").count() == 0 and "Tábor" not in g.evaluate("localStorage.pocasar"); g.click(".days button >> nth=2"); assert g.evaluate("!!dsel")
    g.click(".rain"); assert "Radar" in T(".bar"); g.evaluate("pocBack()"); assert T(".pvn h1") == "Tábor"; g.evaluate("for(let i=CALLS.length;i--;)if(CALLS[i][0]==='radar')CALLS.splice(i,1);R.busy=false;R.at=0;R.try=0")
    g.click(".pvn + [data-a=fav]"); assert PL() == pl0 + ",Tábor" and g.get_attribute(".pvn + [data-a=fav]", "aria-pressed") == "true" and g.locator(".chg").count() == 1 and st["n"] == n + 1
    g.click(".pvn + [data-a=fav]"); assert PL() == pl0 and g.locator(".t").count() == 1; g.click(".pvn + [data-a=fav]")
    g.evaluate("dsel='';pocBack()"); assert g.input_value("#q") == "zl" and g.locator("#fr [aria-pressed=true]").count() == 1
    g.click("#fr [data-a=fav] >> nth=1"); g.wait_for_timeout(100); assert PL() == pl0 + ",Tábor,Písek" and LAST() == w0; g.click("#fr [data-a=fav] >> nth=0"); g.click("#fr [data-a=fav] >> nth=1"); assert PL() == pl0
    # opuštěný náhled po sobě nic nenechá a pozdní odpověď nepřepíše novější hledání
    g.click("#fr .nm >> text=Písek"); g.evaluate("go('set')"); assert g.evaluate("pv===null&&Object.keys(S.cache).length===S.places.length") and g.evaluate("P().name") == cur0
    g.evaluate("go('find')"); assert g.input_value("#q") == "" and g.locator("#fr .nm").count() == 0; g.press("#q", "Enter"); assert "aspoň dvě" in T("#fr")
    g.evaluate("""(async()=>{const o=getj;let w=[];getj=u=>new Promise(f=>w.push(f));const a=srch('stary'),b=srch('novy');w[1]({results:[{name:'Nový',latitude:1,longitude:1}]});await b;w[0]({results:[{name:'Starý',latitude:2,longitude:2}]});await a;
      const c=srch('vlasim');w[2]({results:[{name:'Vlašim',latitude:49.7,longitude:14.9,feature_code:'PPL'},{name:'Vlasim',latitude:49.73,longitude:14.88,feature_code:'AIRF'}]});window.R1=$('#fr').innerText;await c;getj=o})()"""); assert g.locator("#fr .nm").count() == 1 and "Vlašim" in T("#fr")
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); g.evaluate("go('home')"); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    # přetažení míst myší i klávesnicí; hvězdička a vybrané místo drží
    g.evaluate("(()=>{addPlace(41,10,'M1',false);addPlace(42,10,'M2',false);go('place')})()"); NM = lambda: g.locator(".nm b").all_inner_texts()
    assert NM() == ["Praha", "M1", "M2"]; star = g.evaluate("S.places[S.main].name"); cur0 = g.evaluate("P().name")
    def drag(a, rows):
        bb = g.locator(".grip").nth(a).bounding_box(); y = bb["y"] + bb["height"] / 2; x_ = bb["x"] + 20; hh = g.locator(".pr").first.bounding_box()["height"]
        g.mouse.move(x_, y); g.mouse.down(); g.mouse.move(x_, y + rows * hh * .5); g.mouse.move(x_, y + rows * hh); 
    drag(0, 2); g.wait_for_timeout(250); shot("61-drag"); g.mouse.up(); assert NM() == ["M1", "M2", "Praha"], NM()
    drag(2, -1); g.mouse.up(); assert NM() == ["M1", "Praha", "M2"]; drag(1, 9); g.mouse.up(); assert NM() == ["M1", "M2", "Praha"]
    drag(0, 0.3); g.mouse.up(); assert NM() == ["M1", "M2", "Praha"]
    g.focus(".grip >> nth=2"); g.keyboard.press("ArrowUp"); g.keyboard.press("ArrowUp"); assert NM() == ["Praha", "M1", "M2"]
    assert g.evaluate("S.places[S.main].name") == star and g.evaluate("P().name") == cur0
    g.evaluate("delPlace(2);delPlace(1);go('home')")
    # strop 8 míst
    assert g.evaluate("(()=>{for(let i=0;i<12;i++)addPlace(40+i,10,'M'+i,false);const n=S.places.length;while(S.places.length>1)delPlace(1);return n})()") == 8
    assert g.evaluate("Object.keys(S.cache).length") == 1
    g.evaluate("go('home')")
    # nastavení, vzhled, widget
    g.click("[aria-label^=Nastavení]"); shot("2-set"); 
    # srážky na zvolený čas: teď = běžící hodina 22–23 = index 23
    for lab, txt, val in (("Teď", "Srážky teď", 23), ("Za 2 h", "Srážky za 2 hodiny", 25), ("Za 3 h", "Srážky za 3 hodiny", 26), ("Za 6 h", "Srážky za 6 hodin", 29), ("Za 1 h", "Srážky za hodinu", 24)):
        g.click(f".seg >> text='{lab}'"); g.evaluate("go('home')"); assert txt in T(".rain") and T(".rain b").replace("\u00a0", " ") == f"{val} %", (lab, T(".rain")); g.evaluate("go('set')")
    assert g.evaluate("CALLS.filter(c=>c[0]==='rainAt').pop()[1]") == 1
    # text nejde označit, v políčkách ano
    assert g.evaluate("getComputedStyle(document.querySelector('h1')).userSelect") == "none"
    g.evaluate("go('find')"); assert g.evaluate("getComputedStyle(document.querySelector('#q')).userSelect") == "text"; g.evaluate("go('set')")
    g.click("text=Světlý"); assert g.evaluate("document.documentElement.dataset.t") == "light"; shot("3-set-light")
    g.click("text=Přidat na plochu"); shot("4-widget"); g.click("text=Malý 2×2"); g.click("button:text-is('Průhledné')")
    assert g.evaluate("CALLS.some(c=>c[0]==='addWidget'&&c[1]==='small')&&CALLS.some(c=>c[0]==='widgetLook'&&c[2]===40)")
    assert g.evaluate("pocBack()") is True; g.click("[aria-label='Co je nového']"); assert "První verze" in T(); g.evaluate("pocBack()")
    g.click("text=Nahlásit problém"); t = g.input_value("#rt"); assert "Praha" not in t and "50.0" not in t; g.evaluate("pocBack()")
    # zdroje předpovědi: stahuje se až po odchodu, čísla jsou průměr, chybějící dny doplní automatika
    g.clock.run_for(61000); g.evaluate("go('home')"); g.wait_for_timeout(100); base = g.evaluate("view(C(P()).data,Date.now()/1000).days.map(d=>d.v)")
    g.evaluate("go('set')"); g.click("text=Zdroj předpovědi"); n = st["n"]
    g.check("[data-src=ecmwf_ifs025]"); g.check("[data-src=icon_seamless]"); assert not g.is_checked("[data-src='']") and st["n"] == n; shot("60-src")
    g.evaluate("pocBack()"); g.wait_for_timeout(150); assert "Průměr: ECMWF, ICON" in T() and st["n"] > n and st["url"].endswith("&models=best_match,ecmwf_ifs025,icon_seamless"), st
    assert g.evaluate("CALLS.filter(c=>c[0]==='sources').pop()[1]") == "ecmwf_ifs025,icon_seamless"
    v = g.evaluate("view(C(P()).data,Date.now()/1000).days.map(d=>d.v)")
    assert abs(v[0][0] - base[0][0] - 15) < 1e-9 and abs(v[4][0] - base[4][0] - 10) < 1e-9, (v, base)
    g.click("text=Zdroj předpovědi"); g.uncheck("[data-src=ecmwf_ifs025]"); g.uncheck("[data-src=icon_seamless]"); assert g.is_checked("[data-src='']")
    g.evaluate("pocBack()"); g.wait_for_timeout(150); assert "models" not in st["url"] and "Automaticky" in T(); g.clock.run_for(61000)
    # porovnání zdrojů: jeden dotaz, shoda a neshoda
    g.evaluate("CM.f={}"); n = st.get("cv", 0); g.click("text=Porovnání zdrojů"); g.wait_for_selector(".cmp"); assert st["cv"] == n + 1 and st["curl"].count("seamless") == 4
    assert g.locator(".cmp>div").count() == 7 and "Zdroje se neshodnou: srážky od 70 do 130" in T().replace("\u00a0", " "), T()
    assert "používáš" in T(".cmp>div >> nth=0"); g.click("[aria-label='Další den']"); assert "Úterý 22. 12." in T(".dn"); shot("70-cmp")
    for _ in range(4): g.click("[aria-label='Další den']")
    assert "tak daleko nevidí" in T(".cmp>div >> nth=3"); assert st["cv"] == n + 1; g.evaluate("dsel=''")
    # po hodinách: od teď aspoň 24 hodin přes půlnoc, čísla z hodiny k+1
    g.click("text=Po hodinách"); H = g.locator(".hc thead th").all_inner_texts(); assert H[1:4] == ["Teď", "23:00", "Út"] and len(H) == 25, H
    R1 = lambda i: [t.replace("\u00a0", " ").split("\n")[0] for t in g.locator(".hc tbody tr").nth(i).locator("td").all_inner_texts()]
    assert R1(0)[:3] == ["23 %", "24 %", "25 %"] and R1(1)[0] == "33 %" and g.locator(".hc tbody tr").count() == 7
    assert "Nejvíc se neshodnou teď: 23 až 83 %" in T().replace("\u00a0", " "), T(); assert g.locator(".hc th.on").inner_text() == "Automatika"; shot("80-hodiny")
    g.click("[aria-label='Další den']"); H = g.locator(".hc thead th").all_inner_texts(); assert H[1:3] == ["Út", "01:00"] and len(H) == 25 and st["cv"] == n + 1, H
    for w in (320, 390): g.set_viewport_size({"width": w, "height": 844}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    g.click("text=Celý den"); g.evaluate("dsel='';CM.f[key(P())].d.forEach(x=>x.v[5][0]=100);draw()"); hh = [b["height"] for b in (e.bounding_box() for e in g.locator(".cmp>div").all())]; assert max(hh) - min(hh) < 2, hh
    # přesnost proti měření: přeskočí stanici bez teplot, spočítá trefené dny a chybu teploty
    g.click("text=Přesnost"); g.wait_for_timeout(1500); assert g.locator(".acc").count(), (T(), g.evaluate("LG.slice(-4)"), st.get("acc"))
    days = [LASTD - dt.timedelta(k) for k in range(60)]; days = [d for d in days if d != dt.date(2026, 12, 5)]
    def expect(i, per, l):
        D = days[:per]; return sum(not (i and d.toordinal() % (i + 2) == 0) for d in D), i * l * .5
    def check(per, l):
        txt = g.locator(".acc>div").all_inner_texts()[1:]
        for i, name in enumerate(["Automatika", "ECMWF", "ECMWF AI", "ICON", "GFS", "GEM", "UKMO"]):
            row = next(x for x in txt if x.split("\n")[0] == name).replace("\u00a0", " ")
            if l == 7 and i in (3, 6): assert "nevidí" in row; continue
            h, e = expect(i, per, l); assert f"{h} z {per} dní" in row and "±" + f"{e:.1f}".replace(".", ",") + "°" in row, (per, l, row, h, e)
        assert txt[0].startswith("Automatika")
    check(30, 1); assert "Praha test, 6 km" in T() and "Srážky nejlíp trefil: Automatika" in T(); shot("71-acc")
    g.click("text='Týden' >> nth=0"); check(7, 1); g.click("text='Týden' >> nth=1"); check(7, 7); g.click("text='3 dny'"); check(7, 3); g.click("text='Měsíc'"); check(30, 3)
    na = len(st["acc"]); g.click("text='Týden' >> nth=0"); assert len(st["acc"]) == na
    g.click("text='3 měsíce'"); g.wait_for_selector(".acc", timeout=9000); assert "z 80 dní" in T() or "z 79 dní" in T() or "z 90 dní" in T(), T()
    g.evaluate("S.src=['ecmwf_ifs025','gfs_seamless'];draw()"); assert "Tvůj průměr" in T(".acc"); g.evaluate("S.src=[];draw()")
    # mimo Česko
    g.evaluate("(()=>{S.places.push({lat:46.48,lon:30.73,name:'Oděsa'});S.sel=S.places.length-1;go('cmp')})()"); g.wait_for_selector("text=Pro Oděsa přesnost spočítat nejde", timeout=9000)
    g.evaluate("CM.tab='f';delPlace(S.places.length-1);S.sel=0;go('set')")
    # 14 dní dopředu
    assert "forecast_days=15" in st["url"]; g.evaluate("go('home')")
    n15 = g.evaluate("""(()=>{const j=JSON.parse(JSON.stringify(C(P()).data)),h=j.hourly,d=j.daily;const t0=h.time[0],D=d.time[0];for(const n in h)h[n]=Array.from({length:360},(_,k)=>n==='time'?t0+k*3600:h[n][k%160]);for(const n in d)d[n]=Array.from({length:15},(_,k)=>n==='time'?D+k*86400:d[n][k%5]);
      S.cache[key(P())]={data:j,at:Date.now()};go('home');return[document.querySelectorAll('.days button').length,document.querySelectorAll('.hrs>div:not(.sun)').length,document.querySelectorAll('.days button')[14].textContent,scrollTo(0,1200)]})()""")
    assert n15[0] == 15 and n15[1] == 360 - 22 and n15[2].startswith("Po 4. 1."), n15; shot("62-14dni"); g.evaluate("go('set')")
    # srážky teď podle radaru: má přednost před modelem, starý snímek a chyba se neberou
    g.evaluate("go('src')"); g.click("text=Porovnat přesnost"); assert g.locator("[data-a=ctab][data-v=a]").get_attribute("aria-pressed") == "true"; g.evaluate("CM.tab='f';go('home')")
    g.evaluate("delete RN[key(P())];S.rOff=0;S.cache[key(P())].data.current={time:Date.now()/1000|0,temperature_2m:3,apparent_temperature:0,weather_code:3,is_day:1};S.cache[key(P())].data.hourly.precipitation_probability.fill(0);S.cache[key(P())].at=Date.now();draw();auto(P());auto(P())")
    NR = "CALLS.filter(c=>c[0]==='nowRain').length"; nr = g.evaluate(NR); k0 = g.evaluate("key(P())"); assert g.evaluate("CALLS.filter(c=>c[0]==='nowRain').pop().slice(1).join()") == k0
    now_ = lambda s, age=8: g.evaluate("([k,s,a])=>pocNow(k,Date.now()-a*60000,s)", [k0, s, age]); RB = lambda: (T(".rain b").replace("\u00a0", " "), T(".cd"), T(".rain small").strip(), T(".hrs div >> nth=0 >> .pc").replace("\u00a0", " "))
    now_(0); assert RB() == ("0 %", "Zataženo", "Radar", "0 %"), RB()
    now_(1); assert RB()[:2] == ("Možná", "Zataženo, možná slabé srážky") and RB()[3] == "Možná", RB(); shot("81-mozna")
    now_(2); assert RB()[0] == "Ano" and RB()[1] == "Prší" and "teď tu padají" in RB()[2] and g.get_attribute(".hero use", "href") == "#i-rain", RB(); shot("82-ano")
    # síla deště pod mrakem: 22 dBZ (zelená z ostrého snímku 29. 12. 2026) je asi 1 mm/h, stanice tehdy měřila tempo 0,6–1,8
    assert g.locator(".rt").count() == 0; RT = lambda a, s=2, age=8: (g.evaluate("([k,s,a,g])=>pocNow(k,Date.now()-g*60000,s,a)", [k0, s, a, age]), [T(".rt").replace("\u00a0", " ").strip(), g.locator(".rt path[fill='var(--ac)']").count()] if g.locator(".rt").count() else None)[1]
    G = ",".join; assert RT(G(["5"]*20+["0"]*5)) == ["~0,9 mm/h", 2], RT(G(["5"]*25)); shot("9c-sila"); assert [RT(G([str(k)]*25)) for k in (3, 6, 8, 10, 15)] == [["~0,3 mm/h", 1], ["~1,5 mm/h", 2], ["~5 mm/h", 3], ["~15 mm/h", 5], ["~100 mm/h", 5]], [RT(G([str(k)]*25)) for k in (3, 6, 8, 10, 15)]
    assert g.evaluate("[.49,.5,1.9,2,5,14.9,15].map(rateN).join()") == "1,2,2,3,4,4,5" and RT("") is None and RT("17,17,2,1,16") is None and RT(G(["5"]*25), 1) is None and RT(G(["5"]*25), 2, 40) is None
    for w in (320, 411):
        g.set_viewport_size({"width": w, "height": 844}); assert RT(G(["12"]*25))
        q = g.evaluate("(()=>{const r=e=>document.querySelector(e).getBoundingClientRect(),a=r('.rt'),b=r('.sunr,.rain'),c=r('.hero .ico>svg');return[document.documentElement.scrollWidth<=innerWidth,a.right<=innerWidth-15,a.bottom<=b.top+6,a.top>=c.top+c.height*.8]})()"); assert all(q), (w, q)
    g.set_viewport_size({"width": 390, "height": 844}); now_(2)
    g.evaluate("S.rOff=1;draw()"); assert RB()[0] == "0 %" and RB()[1] == "Prší"; g.evaluate("S.rOff=0;S.cache[key(P())].data.current.temperature_2m=0;draw()"); assert RB()[1] == "Sněží"
    now_(2, 40); assert RB()[:2] == ("0 %", "Zataženo"); now_(-1); assert RB()[0] == "0 %"
    g.evaluate("auto(P())"); assert g.evaluate(NR) == nr; g.evaluate("k=>pocNow(k,0,0)", k0); g.clock.run_for(130000); assert g.evaluate(NR) > nr
    g.evaluate("RN[key(P())]={t:0,s:0,next:Date.now()+9e9};S.rOff=1;go('set')")
    # radar: falešné snímky ve stejném rozložení jako ČHMÚ (680×460, mapa vlevo dole, popisek přes mapu)
    MK = """(wet)=>{const c=document.createElement('canvas');c.width=680;c.height=460;const x=c.getContext('2d');
      x.fillStyle='rgb(252,0,0)';x.fillRect(0,0,680,70);x.fillRect(610,82,70,378);x.fillStyle='rgb(192,192,192)';x.fillRect(560,82,38,40);x.fillStyle='rgb(132,108,156)';x.fillRect(300,300,40,40);
      const q=rxy(50.087,14.42);if(wet){x.fillStyle='rgb(0,160,0)';x.fillRect(Math.round(q[0])-12,82+Math.round(q[1])-12,24,24)}x.fillStyle='#000';x.fillRect(2,86,200,8);return c.toDataURL().split(',')[1]}"""
    NOWR = "Math.floor(Date.now()/300000)*300"
    def feed(wet, fut=True):
        g.evaluate("([mk,wet,fut])=>{const f=eval(mk),t=%s;pocRad(t,0,f(wet(0)));if(fut)for(let k=1;k<7;k++)pocRad(t+k*600,k*10,f(wet(k)));for(let k=1;k<7;k++)pocRad(t-k*600,0,f(wet(-k)));pocRadEnd('')}" .replace("wet(","W(").replace("([mk,wet,fut])=>{","([mk,wet,fut])=>{const W=eval(wet);") % NOWR, [MK, wet, fut])
        g.wait_for_function("!R.busy&&!R.wait")
    g.evaluate("go('home')"); g.click(".rain"); assert "Stahuji radar" in T("#rs") and g.evaluate("CALLS.filter(c=>c[0]==='radar').length") == 1
    feed("k=>k>=3"); assert "dorazí asi za 25 min" in T("#rs") or "dorazí asi za 30 min" in T("#rs"), T("#rs")
    assert g.evaluate("R.fr.length") == 13 and T("#rt2") == "poslední snímek"
    # pixely mimo mapu a popisek se do mapy nedostanou, zelená je třída 5
    k = g.evaluate("(()=>{const f=R.fr[12],q=rxy(50.087,14.42),n={};for(const v of f.cls)n[v]=(n[v]||0)+1;return[f.cls[Math.round(q[1])*598+Math.round(q[0])],n]})()")
    assert k[0] == 5 and set(k[1]) == {"0", "5", "17", "18"} and k[1]["5"] == 576, k
    g.wait_for_timeout(50); shot("20-radar-synt")
    g.evaluate("(()=>{const r=document.querySelector('#rr');r.value=12;r.dispatchEvent(new Event('input',{bubbles:true}))})()"); assert T("#rt2") == "předpověď +60 min"
    g.click("#rp"); g.clock.run_for(1500); assert g.evaluate("R.i") != 12; g.click("#rp"); assert g.evaluate("R.play") == 0
    for a in ("Přiblížit", "Přiblížit", "Oddálit", "Moje místo"): g.click(f"[aria-label='{a}']")
    b0 = g.evaluate("[R.x,R.y,R.z]"); m = g.locator("#rc").bounding_box(); g.mouse.move(m["x"]+200, m["y"]+200); g.mouse.down(); g.mouse.move(m["x"]+120, m["y"]+160); g.mouse.up()
    b1 = g.evaluate("[R.x,R.y,R.z]"); assert abs((b1[0]-b0[0])*b0[2]-80) < 1 and b1[2] == b0[2], (b0, b1)
    for _ in range(12): g.click("[aria-label='Oddálit']")
    assert g.evaluate("R.z>=rmin()&&R.x>0&&R.x<598")
    for _ in range(10): g.click("#ro")
    assert g.evaluate("CALLS.filter(c=>c[0]==='radar').length") == 1
    for w, e in (("k=>true", "do hodiny nepřestanou"), ("k=>k<2", "přestanou asi za"), ("k=>false", "Do hodiny bez srážek")): feed(w); assert e in T("#rs"), (e, T("#rs"))
    # jen slabé srážky ve výšce (barva z ostrého snímku 23. 12. 2026) = možná
    mk0 = MK; MK = MK.replace("rgb(0,160,0)", "rgb(132,108,156)"); feed("k=>true"); assert "možná slabě prší" in T("#rs"), T("#rs"); MK = mk0
    g.evaluate("R.fr=[]"); feed("k=>true", False); assert T("#rs") == "Teď tu padají srážky."
    g.evaluate("pocRad(1,0,'nesmysl');pocRadEnd('Radar se nepovedlo stáhnout.')"); g.wait_for_timeout(50); assert g.evaluate("R.fr.length") == 7
    assert "mimo dosah" in g.evaluate("(()=>{const o=S.places;S.places=[{lat:40,lon:10,name:'Řím'}];const t=radText();S.places=o;return t})()")
    g.evaluate("pocBack()"); assert g.is_visible(".hero"); g.evaluate("go('set')")
    # ranní upozornění
    assert g.evaluate("JSON.stringify(CALLS.find(c=>c[0]==='alerts'))") == '["alerts",true,true,true,390,50,50,true,0]'
    g.click("text=Ranní upozornění"); g.fill("#nt", "05:45"); g.click("text=70 %"); g.click("text=65 km/h"); g.uncheck("#nf"); shot("8-alerts")
    assert g.evaluate("JSON.stringify(CALLS.filter(c=>c[0]==='alerts').pop())") == '["alerts",true,false,true,345,70,65,true,0]'
    last = lambda: g.evaluate("JSON.stringify(CALLS.filter(c=>c[0]==='alerts').pop().slice(8))")
    g.check("#nh"); assert last() == "[5]"; g.click("text=8 h"); assert last() == "[8]"; shot("8b-hezky"); g.uncheck("#nh"); assert last() == "[0]"
    g.click("text=Vyzkoušet teď"); assert g.evaluate("CALLS.some(c=>c[0]==='testAlert')"); g.evaluate("pocBack()"); assert "srážky, vítr v 05:45" in T()
    # aktualizace
    g.clock.run_for(61000); g.click("[aria-label='Zkontrolovat aktualizaci']"); g.wait_for_selector("text=Máš nejnovější verzi")
    st["tag"] = "apk-4"; g.clock.run_for(61000); g.click("[aria-label='Zkontrolovat aktualizaci']"); g.wait_for_selector("text=nová verze 4"); shot("5-update")
    g.evaluate("pocBack()"); assert "nová verze 4" in T() and g.locator(".dot").count() == 0; shot("6-home-update"); g.click("text=Později"); assert "nová verze" not in T()
    g.click("[aria-label^=Nastavení]"); g.evaluate("S.upd.t=0"); g.click("#updB"); g.wait_for_function("CALLS.some(c=>c[0]==='webUpdate')"); assert g.evaluate("CALLS.some(c=>c[0]==='webUpdate'&&c[1]===4)")
    g.evaluate("pocUpd('Stahuji novou verzi… 40 %')"); assert "40 %" in T("#updM") and "40 %" in T("#updB") and g.is_disabled("#updB")
    g.evaluate("pocUpd('Staženo. Otevírám Stažené soubory')"); assert T("#updB") == "Nainstalovat" and g.is_enabled("#updB")
    g.evaluate("pocApk()"); assert g.evaluate("CALLS.some(c=>c[0]==='installUpdate'&&c[1].endsWith('apk-4/pocasar.apk'))")
    # GitHub API odmítne: číslo verze přijde záložní cestou a API má pauzu
    st["gh"] = 403; g.clock.run_for(61000); g.click("[aria-label='Zkontrolovat aktualizaci']"); g.wait_for_timeout(100); g.clock.run_for(100); g.wait_for_selector("text=nová verze 5")
    assert g.evaluate("S.upd.url").endswith("/apk-5/pocasar.apk") and g.evaluate("S.updRL>Date.now()") and "Znovu to půjde za" in T("#ucd"); shot("11-upd")
    g.click("[aria-label='Zkontrolovat aktualizaci']"); assert "Právě zkontrolováno" in T(); g.evaluate("pocBack()"); g.click("text=Později")
    assert g.evaluate("pocBack()") is False
    # bez internetu zůstane poslední předpověď a přizná stáří
    g.clock.run_for(61000); st["ok"] = False; g.click(".foot"); g.wait_for_selector("text=Ukazuju poslední předpověď"); assert g.is_visible(".t"); shot("7-offline")
    # server odmítne (429): půl hodiny ani jeden dotaz, widget dostane pauzu taky
    st["ok"] = True; st["code"] = 429; g.clock.run_for(11000); g.click(".foot"); g.wait_for_selector("text=dává pauzu"); n = st["n"]
    assert g.evaluate("CALLS.some(c=>c[0]==='pause'&&c[1]===30)")
    for _ in range(25): g.clock.run_for(61000); g.click(".foot")
    assert st["n"] == n, (st["n"], n)
    st["code"] = 200; g.clock.run_for(420000); g.wait_for_timeout(150); assert "pauzu" not in T() and st["n"] == n + 1, (st["n"], n)
    # strop dotazů za 10 minut
    n = st["n"]; g.evaluate("(async()=>{for(let i=0;i<60;i++)await load({lat:i,lon:1,name:'x'})})()"); g.wait_for_timeout(1500); assert st["n"] - n <= 30, st["n"] - n
    # pravidla výpočtu na náhodných časech
    bad = g.evaluate("""j=>{const o=[];for(let n=0;n<500;n++){const now=j.hourly.time[0]+Math.random()*165*3600,v=view(j,now),i=Math.floor((now-j.hourly.time[0])/3600);
      const hz=v.hours[1];if(hz&&v.rain!==hz.p)o.push('rain '+now);if(i<165&&v.rain!==j.hourly.precipitation_probability[i+2]+' %')o.push('idx '+now);if(v.days.length>15||v.days[0].d!==v.today||v.days.some(d=>!v.hours.some(h=>h.d===d.d)))o.push('len')}
      if(view(j,j.hourly.time[0]-1)||view(j,j.hourly.time[167]+3600))o.push('mimo rozsah');for(let c=0;c<100;c++)for(const d of[0,1])if(!document.getElementById('i-'+kind(c,d)))o.push('ikona '+c);return o}""", fc())
    assert not bad, bad[:5]
    g.evaluate("go('home')"); shot("63-datum")
    for w in (320, 360, 430):
        g.set_viewport_size({"width": w, "height": 740})
        # sloupečky: den, číslo a měsíc začínají (číslo končí) ve všech řádcích stejně a nepřekrývají se
        assert g.evaluate("(()=>{const q=[...document.querySelectorAll('.dt')].map(b=>[...b.children].map(e=>{const r=document.createRange();r.selectNodeContents(e);const x=r.getBoundingClientRect();return[x.left,x.right]}));const eq=f=>Math.max(...q.map(f))-Math.min(...q.map(f))<1;return eq(a=>a[0][0])&&eq(a=>a[1][1])&&eq(a=>a[2][0])&&q.every(a=>a[0][1]<=a[1][0]&&a[1][1]<=a[2][0])})()"), w
        assert g.evaluate("[...document.querySelectorAll('.days button')].every(b=>{const r=document.createRange();r.selectNodeContents(b.querySelector('.dt').lastChild);return r.getBoundingClientRect().right<=b.querySelector('svg').getBoundingClientRect().left})"), w
        g.set_viewport_size({"width": w, "height": 740}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    # přechod z verze 1.0: jedno místo se nesmí ztratit
    y = x.new_page(); y.on("pageerror", lambda e: errs.append(str(e) + (e.stack or "")[:900])); y.clock.install(time=NOW)
    y.add_init_script("localStorage.setItem('pocasar',JSON.stringify(%s))" % json.dumps({"place": {"lat": 49.22, "lon": 17.66, "name": "Zlín"}, "gps": False, "data": fc(), "at": NOW * 1000 - 60000, "theme": "light", "nAsk": 1, "updAuto": 0}))
    n = st["n"]; y.goto("http://app/index.html"); y.wait_for_selector(".t"); assert "Zlín" in y.inner_text(".place") and st["n"] == n
    assert "Nové ve verzi" not in y.inner_text("#app") and y.evaluate("document.documentElement.dataset.t") == "light"
    if OUT: y.screenshot(path=OUT / "12-news.png")
    assert not errs, errs
    print("OK")
