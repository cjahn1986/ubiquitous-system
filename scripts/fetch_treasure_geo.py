#!/usr/bin/env python3
"""Fetch and simplify the open geography the treasure console draws.

Sources (all free, no keys):
  counties  US Census TIGERweb (State_County layer 1), Colorado only
  rivers    USGS NHDPlus small-scale flowlines (hydro.nationalmap.gov layer 4)
  places    Wikipedia coordinates API, for the titles in treasure/data/src/places.txt

Writes treasure/data/geo/{counties,rivers,places}.json (small, committed).
Run:  python3 -I scripts/fetch_treasure_geo.py [counties|rivers|places|all]
"""
import json, subprocess, sys, time, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEO = ROOT / "treasure" / "data" / "geo"
UA = "Mozilla/5.0 (X11; Linux x86_64) research-notebook"
RIVERS = ["Arkansas River", "Purgatoire River", "Huerfano River", "Cucharas River",
          "Saint Charles River", "Fountain Creek", "Apishapa River", "Rio Grande",
          "Grape Creek", "Greenhorn Creek", "Conejos River", "Culebra Creek",
          "Big Sandy Creek", "Timpas Creek", "Chacuaco Creek", "Trinchera Creek"]
BBOX = (-106.3, 36.99, -102.0, 38.9)


def get(url, params):
    """curl honours the session proxy and CA bundle; urllib is refused by some hosts."""
    q = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        out = subprocess.run(["curl", "-s", "--max-time", "120", "-A", UA, q],
                             capture_output=True, check=True).stdout
        try:
            return json.loads(out)
        except ValueError:          # rate-limited or empty reply: back off and retry
            time.sleep(5 * (attempt + 1))
    raise SystemExit("no JSON from " + url)


def rdp(pts, eps):
    """Ramer-Douglas-Peucker line simplification (degrees)."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    norm = (dx * dx + dy * dy) ** 0.5 or 1e-12
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm
        if d > dmax:
            dmax, idx = d, i
    if dmax <= eps:
        return [pts[0], pts[-1]]
    return rdp(pts[: idx + 1], eps)[:-1] + rdp(pts[idx:], eps)


def rdp_ring(ring, eps):
    """Simplify a closed ring: split at the vertex farthest from the first, simplify both halves."""
    if len(ring) < 5:
        return ring
    x0, y0 = ring[0]
    k = max(range(len(ring)), key=lambda i: (ring[i][0] - x0) ** 2 + (ring[i][1] - y0) ** 2)
    a, b = rdp(ring[: k + 1], eps), rdp(ring[k:], eps)
    out = a[:-1] + b
    return out if len(out) >= 4 else ring


def q(pt, nd=3):
    return [round(pt[0], nd), round(pt[1], nd)]


def counties():
    d = get("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query",
            {"where": "STATE='08'", "outFields": "NAME,GEOID", "returnGeometry": "true", "outSR": "4326",
             "maxAllowableOffset": "0.008", "geometryPrecision": "4", "f": "geojson"})
    feats = []
    for f in d["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings = [[q(p) for p in rdp_ring(ring, 0.003)] for poly in polys for ring in poly]
        feats.append({"name": f["properties"]["NAME"].replace(" County", ""),
                      "geoid": f["properties"]["GEOID"], "rings": rings})
    feats.sort(key=lambda f: f["name"])
    out = {"source": "US Census Bureau TIGERweb, State_County MapServer layer 1",
           "fetched": __import__("datetime").date.today().isoformat(), "counties": feats}
    (GEO / "counties.json").write_text(json.dumps(out, separators=(",", ":")))
    print("counties:", len(feats))


def rivers():
    names = ",".join("'%s'" % n for n in RIVERS)
    d = get("https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/4/query",
            {"where": "gnis_name IN (%s)" % names, "geometry": ",".join(map(str, BBOX)),
             "geometryType": "esriGeometryEnvelope", "inSR": "4326", "spatialRel": "esriSpatialRelIntersects",
             "outFields": "gnis_name", "outSR": "4326", "maxAllowableOffset": "0.006",
             "geometryPrecision": "4", "f": "geojson"})
    by = {}
    for f in d["features"]:
        g = f["geometry"]
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        for ln in lines:
            s = [q(p) for p in rdp(ln, 0.004)]
            if len(s) >= 2:
                by.setdefault(f["properties"]["GNIS_NAME"], []).append(s)
    out = {"source": "USGS National Hydrography Dataset (NHDPlus small-scale flowlines)",
           "fetched": __import__("datetime").date.today().isoformat(),
           "rivers": [{"name": k, "lines": v} for k, v in sorted(by.items())]}
    (GEO / "rivers.json").write_text(json.dumps(out, separators=(",", ":")))
    print("rivers:", {k: len(v) for k, v in by.items()})


def places():
    titles = [t.strip() for t in (ROOT / "treasure/data/src/places.txt").read_text().splitlines()
              if t.strip() and not t.startswith("#")]
    out = {}
    for i in range(0, len(titles), 30):
        d = get("https://en.wikipedia.org/w/api.php",
                {"action": "query", "prop": "coordinates", "titles": "|".join(titles[i:i + 30]),
                 "format": "json", "redirects": 1, "colimit": "max"})["query"]
        norm = {n["to"]: n["from"] for n in d.get("normalized", [])}
        red = {r["to"]: r["from"] for r in d.get("redirects", [])}
        for p in d["pages"].values():
            t = p.get("title"); src = norm.get(red.get(t, t), red.get(t, t))
            c = (p.get("coordinates") or [None])[0]
            if c:
                out[src] = {"lat": round(c["lat"], 4), "lon": round(c["lon"], 4),
                            "source": "https://en.wikipedia.org/wiki/" + t.replace(" ", "_")}
        time.sleep(2)
    (GEO / "places.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    missing = [t for t in titles if t not in out]
    print("places:", len(out), "missing:", missing)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    GEO.mkdir(parents=True, exist_ok=True)
    for name, fn in (("counties", counties), ("rivers", rivers), ("places", places)):
        if what in (name, "all"):
            fn()
