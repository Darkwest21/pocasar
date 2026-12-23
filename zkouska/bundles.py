import hashlib, json, pathlib, zipfile
www = pathlib.Path('android/app/src/main/assets/www'); nat = pathlib.Path('android/app/build/native.txt').read_text()
def make(n, html, nat=nat, bad=False):
    d = pathlib.Path(f'srv/apk-{n}'); d.mkdir(parents=True)
    with zipfile.ZipFile(d / 'web.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for f in www.rglob('*'):
            if f.is_file() and f.name != 'index.html': z.write(f, f.relative_to(www))
        z.writestr('index.html', html)
    b = (d / 'web.zip').read_bytes()
    (d / 'web.json').write_text(json.dumps({'n': n, 'nat': nat, 'sha256': '0' * 64 if bad else hashlib.sha256(b).hexdigest(), 'size': len(b)}))
s = (www / 'index.html').read_text()
good = s.replace('</body>', '<script>window.NOVE=5</script></body>'); assert good != s
make(5, good); make(6, '<html><body><script>window.ROZBITE=1</script>rozbite</body></html>'); make(7, good, nat='jiny'); make(8, good, bad=True)
