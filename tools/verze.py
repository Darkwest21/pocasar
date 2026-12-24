#!/usr/bin/env python3
"""Číslo verze: jedno celé číslo všude (appka, Co je nového, GitHub, versionCode).

Píše se na jediném místě, jako první položka CHLOG v index.html. Každé vydání = o 1 víc než poslední.
S --vydat se navíc ověří, že je číslo vyšší než poslední vydání na GitHubu, a uloží se do VERZE pro další kroky."""
import os, pathlib, re, subprocess, sys
t = pathlib.Path(__file__).resolve().parent.parent.joinpath("index.html").read_text(encoding="utf-8")
i = t.index("const CHLOG=[")
cisla = [m[0] or m[1] for m in re.findall(r"""\[(?:"([\d.]+)"|'([\d.]+)'),["']\d+\. \d+\. \d+["']""", t[i:])]
if not cisla or not all(re.fullmatch(r"\d+", c) for c in cisla):
    sys.exit("::error::Verze v CHLOG musí být celá čísla, třeba 22. Žádné 0.14 ani 1.0.22, viz README.")
cisla = [int(c) for c in cisla]
if cisla != sorted(set(cisla), reverse=True):
    sys.exit("::error::Verze v CHLOG musí jít od nejvyšší k nejnižší a žádná dvakrát.")
v = cisla[0]
m = re.search(r'const VER="([^"]*)"', t)
if m and m[1] != str(v):
    sys.exit(f"::error::VER je {m[1]}, ale první položka CHLOG je {v}. Musí být stejné.")
if "--vydat" in sys.argv:
    tagy = subprocess.run(["gh", "api", "--paginate", f"repos/{os.environ['GITHUB_REPOSITORY']}/releases?per_page=100", "-q", ".[].tag_name"], capture_output=True, text=True, check=True).stdout.split()
    posl = max([int(x[1]) for x in (re.fullmatch(r"(?:apk-|v\d+\.\d+\.)(\d+)", s) for s in tagy) if x], default=0)
    if v <= posl:
        sys.exit(f"::error::Verze {v} už vyšla (poslední je {posl}). Přidej do CHLOG novou položku s číslem {posl + 1}.")
if os.environ.get("GITHUB_ENV"):
    with open(os.environ["GITHUB_ENV"], "a") as f: f.write(f"VERZE={v}\n")
print(v)
