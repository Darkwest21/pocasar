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
                 "precipitation_probability": [k % 101 for k in range(n)], "weather_code": [[0,2,3,45,61,73,95][k % 7] for k in range(n)], "is_day": [int(8 <= k % 24 < 16) for k in range(n)]},
      "daily": {"time": [MID + k*86400 for k in range(7)], "weather_code": [61,3,0,0,2,73,45], "temperature_2m_max": [4,3,2,1,3,-10,0], "temperature_2m_min": [0,-1,-4,-5,-12,-15,-3], "precipitation_probability_max": [70,30,5,0,100,None,20]}}
BR = """window.CALLS=[];window.PocasarApp=new Proxy({},{get:(t,k)=>(...a)=>{CALLS.push([k,...a]);if(k==='version')return 3;if(k==='notifOk')return true;if(k==='nativeLog')return 'log';if(k==='locate')setTimeout(()=>pocLoc({lat:50.087,lon:14.42,name:'Praha'}),20)}});"""
with sync_playwright() as p:
    b = p.chromium.launch()
    x = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1.5, timezone_id="Europe/Prague", locale="cs-CZ")
    st = {"ok": True, "tag": "apk-3"}
    def r(route):
        u = route.request.url
        if not st["ok"]: return route.abort()
        H = {"Access-Control-Allow-Origin": "*"}
        if "/v1/forecast" in u: return route.fulfill(json=fc(), headers=H)
        if "/v1/search" in u: return route.fulfill(json={"results": [{"name": "Zlín", "latitude": 49.22, "longitude": 17.66, "admin1": "Zlínský kraj", "country": "Česko"}]}, headers=H)
        if "api.github.com" in u: return route.fulfill(json={"tag_name": st["tag"], "assets": [{"name": "pocasar.apk", "size": 2200000, "browser_download_url": "https://github.com/Darkwest21/pocasar/releases/download/apk-4/pocasar.apk"}]}, headers=H)
        return route.continue_()
    x.route(re.compile("^https:"), r)
    x.route(re.compile("^http://app/"), lambda q: q.fulfill(path=ROOT / q.request.url.split("/")[-1]))
    x.add_init_script(BR)
    g = x.new_page(); errs = []
    g.on("pageerror", lambda e: errs.append(str(e)))
    g.clock.install(time=NOW); 
    def shot(n):
        if OUT: g.screenshot(path=OUT / f"{n}.png")
    T = lambda s="#app": g.inner_text(s)
    g.goto("http://app/index.html"); assert "Kde chceš počasí" in T(); shot("0-start")
    # ručně zadané město
    g.fill("#q", "zlin"); g.click("text=Hledat"); g.click("text=Zlínský kraj"); g.wait_for_selector(".t")
    assert T(".t") == "0°", T(".t"); assert "Pocitově −5°" in T(); assert "Polojasno" in T()
    # 22:30 -> za hodinu 23:30 -> hodina 23–24 -> hodnota s časem 24:00 = index 24
    assert T(".rain b").replace("\u00a0", " ") == "24 %", T(".rain b")
    assert T(".hrs div >> nth=0").split() == ["23:00", g.inner_text(".hrs div >> nth=0 >> b"), "24", "%"]
    d = T(".days"); assert d.startswith("Úterý") and "Pondělí" not in d and "Neděle" in d and "–" in d, d
    shot("1-home")
    c = g.evaluate("CALLS.filter(c=>c[0]==='saved')"); assert c and c[-1][1:3] == ["49.22", "17.66"] and json.loads(c[-1][3])["hourly"]
    # poloha
    g.click(".place"); g.click("text=Použít moji polohu"); g.wait_for_timeout(100); g.clock.run_for(100); g.wait_for_selector("text=Praha"); g.wait_for_selector(".t")
    # nastavení, vzhled, widget
    g.click("[aria-label=Nastavení]"); shot("2-set"); g.click("text=Světlý"); assert g.evaluate("document.documentElement.dataset.t") == "light"; shot("3-set-light")
    g.click("text=Přidat na plochu"); shot("4-widget"); g.click("text=Malý 2×2"); g.click("button:text-is('Průhledné')")
    assert g.evaluate("CALLS.some(c=>c[0]==='addWidget'&&c[1]==='small')&&CALLS.some(c=>c[0]==='widgetLook'&&c[2]===40)")
    assert g.evaluate("pocBack()") is True; g.click("[aria-label='Co je nového']"); assert "První verze" in T(); g.evaluate("pocBack()")
    g.click("text=Nahlásit problém"); t = g.input_value("#rt"); assert "Praha" not in t and "50.0" not in t; g.evaluate("pocBack()")
    # ranní upozornění
    assert g.evaluate("JSON.stringify(CALLS.find(c=>c[0]==='alerts'))") == '["alerts",true,true,390,50]'
    g.click("text=Ranní upozornění"); g.fill("#nt", "05:45"); g.click("text=70 %"); g.uncheck("#nf"); shot("8-alerts")
    assert g.evaluate("JSON.stringify(CALLS.filter(c=>c[0]==='alerts').pop())") == '["alerts",true,false,345,70]'
    g.click("text=Vyzkoušet teď"); assert g.evaluate("CALLS.some(c=>c[0]==='testAlert')"); g.evaluate("pocBack()"); assert "srážky v 05:45" in T()
    # aktualizace
    g.clock.run_for(61000); g.click("[aria-label='Zkontrolovat aktualizaci']"); g.wait_for_selector("text=Máš nejnovější verzi")
    st["tag"] = "apk-4"; g.clock.run_for(61000); g.click("[aria-label='Zkontrolovat aktualizaci']"); g.wait_for_selector("text=nová verze 4"); shot("5-update")
    g.evaluate("pocBack()"); assert "nová verze 4" in T(); shot("6-home-update"); g.click("text=Později"); assert "nová verze" not in T()
    g.click("[aria-label=Nastavení]"); g.click("text=Stáhnout a aktualizovat"); assert g.evaluate("CALLS.some(c=>c[0]==='installUpdate'&&c[1].endsWith('apk-4/pocasar.apk'))")
    g.evaluate("pocUpd('Stahuji novou verzi… 40 %')"); assert "40 %" in T("#updM"); g.evaluate("pocBack()")
    assert g.evaluate("pocBack()") is False
    # bez internetu zůstane poslední předpověď a přizná stáří
    st["ok"] = False; g.click(".foot"); g.wait_for_selector("text=Ukazuju poslední předpověď"); assert g.is_visible(".t"); shot("7-offline")
    # pravidla výpočtu na náhodných časech
    bad = g.evaluate("""j=>{const o=[];for(let n=0;n<500;n++){const now=j.hourly.time[0]+Math.random()*165*3600,v=view(j,now),i=Math.floor((now-j.hourly.time[0])/3600);
      if(v.rain!==v.hours[0].p)o.push('rain '+now);if(v.rain!==j.hourly.precipitation_probability[i+2]+' %')o.push('idx '+now);if(v.days.length>6||v.hours.length>48)o.push('len')}
      if(view(j,j.hourly.time[0]-1)||view(j,j.hourly.time[167]+3600))o.push('mimo rozsah');for(let c=0;c<100;c++)for(const d of[0,1])if(!document.getElementById('i-'+kind(c,d)))o.push('ikona '+c);return o}""", fc())
    assert not bad, bad[:5]
    for w in (320, 360, 430):
        g.set_viewport_size({"width": w, "height": 740}); assert g.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    assert not errs, errs
    print("OK")
