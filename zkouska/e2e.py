import json, subprocess, sys, time, urllib.request, functools, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import websocket
app = sys.argv[1]; pkg = 'cz.darkwest.' + app
obj = {'pocasar': 'PocasarApp', 'stromar': 'StromarApp', 'grafar': 'GrafarApp'}[app]
ver = f"window.{obj}.{'versionCode' if app == 'grafar' else 'version'}()"
sh = lambda c: subprocess.run(['adb', 'shell', c], capture_output=True, text=True).stdout.strip()
srv = ThreadingHTTPServer(('0.0.0.0', 8000), functools.partial(SimpleHTTPRequestHandler, directory='srv'))
threading.Thread(target=srv.serve_forever, daemon=True).start()
fails = []
def check(name, ok, extra=''):
    print(('OK   ' if ok else 'CHYBA'), name, extra, flush=True)
    if not ok: fails.append(name)
def ev(js):
    for _ in range(5):
        try:
            pid = sh('pidof ' + pkg)
            subprocess.run(['adb', 'forward', 'tcp:9222', f'localabstract:webview_devtools_remote_{pid}'], capture_output=True)
            pages = json.load(urllib.request.urlopen('http://127.0.0.1:9222/json', timeout=10))
            page = [p for p in pages if p['type'] == 'page' and 'index.html' in p['url'] and '#widget' not in p['url']][0]
            ws = websocket.create_connection(page['webSocketDebuggerUrl'], suppress_origin=True, timeout=15)
            ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {'expression': js, 'returnByValue': True}}))
            while True:
                m = json.loads(ws.recv())
                if m.get('id') == 1: break
            ws.close()
            r = m['result']
            if 'exceptionDetails' in r: return 'JSERR ' + r['exceptionDetails'].get('text', '')
            return r['result'].get('value')
        except Exception as e:
            err = e; time.sleep(3)
    return 'ERR ' + str(err)
def start():
    sh(f'am start -n {pkg}/cz.{app}.MainActivity'); time.sleep(12)
HOOK = "window.MSG=[];window.APKFLAG=0;window.pocApk=()=>{window.APKFLAG=1};for(const k of ['pocUpd','grafarUpd']){const o=window[k];window[k]=t=>{MSG.push(t);o&&o(t)}};1"
def upd(n, wait=8):
    ev(HOOK); ev(f'{obj}.webUpdate({n});1'); time.sleep(wait)
    return str(ev('JSON.stringify(window.MSG||[])'))
def shot(n):
    open(f'shots/{n}.png', 'wb').write(subprocess.run(['adb', 'exec-out', 'screencap', '-p'], capture_output=True).stdout)
subprocess.run(['adb', 'logcat', '-c'])
r = subprocess.run(['adb', 'install', '-r', 'app.apk'], capture_output=True, text=True); check('instalace APK', 'Success' in r.stdout, r.stdout + r.stderr)
start(); shot('1-start')
before = sh('ls /sdcard/Download')
check('verze z APK je 1', ev(ver) == 1, ev(ver))
ev("localStorage.setItem('zkouska','drzi');1")
m = upd(8); check('poškozený balíček se odmítne', 'nepovedla' in m and ev(ver) == 1, m)
ev(HOOK); ev(f'{obj}.webUpdate(7);1'); time.sleep(8); check('změna nativní části chce APK', ev('window.APKFLAG') == 1 and ev(ver) == 1)
pid = sh('pidof ' + pkg)
upd(5, 15); shot('2-po-aktualizaci')
check('nový obsah se načetl', ev('window.NOVE') == 5, ev('window.NOVE'))
check('číslo verze je 5', ev(ver) == 5, ev(ver))
check('bez restartu procesu', sh('pidof ' + pkg) == pid)
check('uložená data zůstala', ev("localStorage.getItem('zkouska')") == 'drzi')
time.sleep(25); check('po 25 s se dobrá verze nevrátila', ev('window.NOVE') == 5)
sh('am force-stop ' + pkg); start(); check('po znovuspuštění zůstává nová', ev('window.NOVE') == 5 and ev(ver) == 5)
upd(6, 35); shot('3-po-rozbite')
check('rozbitá verze se vrátí zpět', ev(ver) == 1 and ev(f'typeof window.{obj}') == 'object' and ev('!!window.ROZBITE') is False, ev(ver))
m = upd(6, 4); check('rozbitá se znovu nestahuje', 'nefungovala' in m, m)
upd(5, 15); check('další dobrá verze jde nainstalovat', ev(ver) == 5)
check('nic ve Stažených', sh('ls /sdcard/Download') == before, sh('ls /sdcard/Download'))
log = subprocess.run(['adb', 'logcat', '-d'], capture_output=True, text=True, errors='replace').stdout
crash = [l for l in log.splitlines() if 'FATAL EXCEPTION' in l or f'ANR in {pkg}' in l]
check('žádný pád', not crash, crash[:3])
print('VYSLEDEK', app, 'chyb:', len(fails), fails)
sys.exit(1 if fails else 0)
