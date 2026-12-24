# Počasář

Jednoduché počasí pro Android s widgetem: teplota, srážky za hodinu v % a předpověď.

- `index.html` – celá appka, `android/` – obal, widgety a aktualizace
- `tools/icons.py` – symboly počasí pro appku i widget
- `test/test_app.py` – průchod appkou v prohlížeči (Playwright)
- APK staví GitHub Actions, podpis je v secretu `KLIC` (`heslo:base64 klíče`)

Data: [Open-Meteo.com](https://open-meteo.com/), radar [ČHMÚ](https://opendata.chmi.cz/) (CC BY 4.0), hranice Natural Earth. Písmo: Figtree (OFL).

## Verze
Jedno celé číslo všude: v appce, v „Co je nového“, v názvu vydání na GitHubu i v Androidu. Nikdy 0.14, 1.12 ani 1.0.22.
Číslo se píše jen jednou, jako první položka `CHLOG` v `index.html`. Každé vydání = o 1 víc než poslední, jinak `tools/verze.py` sestavení zastaví.
Vydání se jmenuje „Název číslo“ (třeba „Stromář 22“), značka je `apk-číslo`.
