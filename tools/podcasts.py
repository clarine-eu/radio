#!/usr/bin/env python3
"""Leest podcasts.config.json, haalt elke RSS-feed op en schrijft podcasts.json.

Draait in een GitHub Action (zie .github/workflows/podcasts.yml), zodat de
web-app zelf geen feeds van andere sites hoeft op te halen (CORS).
Lukt een feed niet, dan blijven de vorige gegevens van die podcast behouden.
"""
import datetime
import email.utils
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "podcasts.config.json")
OUT = os.path.join(ROOT, "podcasts.json")
MAX_EPS = 20
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
HDR = {"User-Agent": "clarine-radio/1.0 (+https://github.com/clarine-eu/radio)"}


def get(url):
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def feed_url(show):
    if show.get("feed"):
        return show["feed"]
    data = json.loads(get(f"https://itunes.apple.com/lookup?id={show['apple']}&entity=podcast"))
    return data["results"][0]["feedUrl"]


def seconds(txt):
    if not txt:
        return 0
    txt = txt.strip()
    try:
        if ":" in txt:
            s = 0
            for part in txt.split(":"):
                s = s * 60 + int(float(part))
            return s
        return int(float(txt))
    except ValueError:
        return 0


def iso(txt):
    try:
        d = email.utils.parsedate_to_datetime(txt)
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ""


def parse(xml):
    ch = ET.fromstring(xml).find("channel")
    img = ""
    el = ch.find(IT + "image")
    if el is not None:
        img = el.get("href") or ""
    if not img:
        img = ch.findtext("image/url") or ""
    eps = []
    for it in ch.findall("item"):
        enc = it.find("enclosure")
        if enc is None or not enc.get("url"):
            continue
        eps.append({
            "t": (it.findtext("title") or "").strip(),
            "d": iso(it.findtext("pubDate") or ""),
            "s": seconds(it.findtext(IT + "duration")),
            "u": enc.get("url").strip(),
            "m": enc.get("type") or "",
        })
    eps.sort(key=lambda e: e["d"], reverse=True)
    return img, eps


def main():
    with open(CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    old = {}
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                old = {s["id"]: s for s in json.load(f).get("shows", [])}
        except Exception:
            old = {}
    shows, errors = [], 0
    for show in cfg["shows"]:
        base = {k: show[k] for k in ("id", "k", "title", "by", "c")}
        try:
            url = feed_url(show)
            img, eps = parse(get(url))
            if show.get("reeks"):  # afgeronde reeks: vanaf aflevering 1
                eps = sorted(eps, key=lambda e: e["d"])
            if not eps:
                raise ValueError("geen afleveringen met audio")
            shows.append({**base, "reeks": bool(show.get("reeks")), "img": img, "eps": eps[:MAX_EPS]})
            print(f"ok   {show['id']}: {len(eps)} afleveringen")
        except Exception as e:  # noqa: BLE001
            errors += 1
            print(f"FOUT {show['id']}: {e}", file=sys.stderr)
            prev = old.get(show["id"])
            if prev:
                shows.append({**base, "reeks": bool(show.get("reeks")), "img": prev.get("img", ""), "eps": prev.get("eps", [])})
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"shows": shows}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    if errors == len(cfg["shows"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
