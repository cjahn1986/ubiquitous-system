#!/usr/bin/env python3
"""treasure.py: field-geometry toolkit for the Colorado treasure-research team.

Standard library only. Every number states its assumptions. `align` reports a
verdict against a random null, the repo's core discipline.

Usage:
  python3 treasure.py units 500 vara                    # convert old Spanish / survey units
  python3 treasure.py walk --start 38.2675,-104.6097 --step 210:500:vara --step 95:1:legua \
                          --declination 13.5 --vary      # walk a waybill; spread over unit readings
  python3 treasure.py sun --lat 37.0097 --lon -102.7484 --date 2026-03-20 [--horizon 2.0]
  python3 treasure.py sun --lat 37.0097 --lon -102.7484 --events 2026  # equinoxes & solstices
  python3 treasure.py align points.csv [--tol 30] [--trials 2000]      # do the marks line up beyond chance?
  python3 treasure.py align --demo
  python3 treasure.py grade caverna-del-oro              # summarize a case's findings by grade

points.csv: "lat,lon[,label]" per line. Bearings are degrees clockwise from north.
--declination is degrees EAST of true north (magnetic bearing + declination = true bearing).
"""
import argparse, datetime as dt, json, math, random, sys
from pathlib import Path

R_EARTH = 6371008.8  # mean Earth radius, m

# Unit -> (metres, note). Varas varied by region and period; the spread is the point.
UNITS = {
    "m": (1.0, "metre"),
    "km": (1000.0, "kilometre"),
    "ft": (0.3048, "international foot"),
    "mi": (1609.344, "statute mile"),
    "chain": (20.1168, "Gunter's chain (GLO surveys: 80 chains = 1 mile)"),
    "link": (0.201168, "Gunter's link (1/100 chain)"),
    "rod": (5.0292, "rod/pole/perch"),
    "vara": (0.8359, "vara de Burgos/Castilla, ~83.59 cm (legal standard)"),
    "vara-tx": (0.8467, "Texas/Mexican vara, 33 1/3 in (US land usage)"),
    "vara-ca": (0.8382, "California vara, 33 in"),
    "pie": (0.8359 / 3, "Castilian foot, 1/3 vara"),
    "paso": (0.8359 * 5 / 3, "paso (geometric pace), 5 pies, ~1.39 m"),
    "paso-simple": (0.8359 * 5 / 6, "single step, ~0.70 m"),
    "estadal": (0.8359 * 4, "estadal, 4 varas"),
    "cordel": (0.8359 * 50, "cordel, 50 varas"),
    "legua": (0.8359 * 5000, "legua legal, 5,000 varas, ~4.18 km"),
    "legua-comun": (0.8359 * 20000 / 3, "legua común, 6,666 2/3 varas, ~5.57 km"),
}
# Alternative readings of a written unit, for --vary
ALTS = {"vara": ["vara", "vara-tx", "vara-ca"], "paso": ["paso", "paso-simple"],
        "legua": ["legua", "legua-comun"], "legua-comun": ["legua", "legua-comun"],
        "paso-simple": ["paso", "paso-simple"], "vara-tx": ["vara", "vara-tx", "vara-ca"]}


# ------------------------------------------------------------------ geometry
def destination(lat, lon, bearing_deg, dist_m):
    """Great-circle destination point."""
    p1, l1, b, d = math.radians(lat), math.radians(lon), math.radians(bearing_deg), dist_m / R_EARTH
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def haversine(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def bearing(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def to_xy(points, origin):
    """Local equirectangular metres around origin (fine over tens of km)."""
    k = math.cos(math.radians(origin[0]))
    return [((p[1] - origin[1]) * math.radians(1) * R_EARTH * k, (p[0] - origin[0]) * math.radians(1) * R_EARTH)
            for p in points]


# ------------------------------------------------------------------ units
def cmd_units(a):
    if a.unit not in UNITS:
        sys.exit("unknown unit %r; choose from: %s" % (a.unit, ", ".join(UNITS)))
    metres = a.value * UNITS[a.unit][0]
    print("%g %s = %.2f m   (%s)" % (a.value, a.unit, metres, UNITS[a.unit][1]))
    for u, (m, note) in UNITS.items():
        if u != a.unit:
            print("  %-12s %14.4f   %s" % (u, metres / m, note))


# ------------------------------------------------------------------ walk
def parse_step(s):
    try:
        b, d, u = s.split(":")
        b, d = float(b), float(d)
    except ValueError:
        sys.exit("step must look like BEARING:DISTANCE:UNIT, e.g. 210:500:vara")
    if u not in UNITS:
        sys.exit("unknown unit %r in step %r" % (u, s))
    return b, d, u


def run_walk(start, steps, decl, units_override=None):
    lat, lon = start
    path = [(lat, lon)]
    for i, (b, d, u) in enumerate(steps):
        u = units_override[i] if units_override else u
        lat, lon = destination(lat, lon, b + decl, d * UNITS[u][0])
        path.append((lat, lon))
    return path


def cmd_walk(a):
    start = tuple(float(x) for x in a.start.split(","))
    steps = [parse_step(s) for s in a.step]
    path = run_walk(start, steps, a.declination)
    print("Start %.5f, %.5f   declination %+.2f° (east +)%s" % (start[0], start[1], a.declination,
          "" if a.declination else "  <- bearings treated as TRUE; give --declination for magnetic bearings"))
    for (b, d, u), p in zip(steps, path[1:]):
        print("  %6.1f° mag -> %6.1f° true, %g %s (%.0f m)  ->  %.5f, %.5f" % (b, b + a.declination, d, u, d * UNITS[u][0], p[0], p[1]))
    end = path[-1]
    print("End   %.5f, %.5f   (%.0f m, %.1f° from start)" % (end[0], end[1], haversine(start, end), bearing(start, end)))
    if a.vary:
        import itertools
        choices = [ALTS.get(u, [u]) for _, _, u in steps]
        decls = sorted({a.declination - a.decl_spread, a.declination, a.declination + a.decl_spread})
        ends = []
        for combo in itertools.product(*choices):
            for dcl in decls:
                e = run_walk(start, steps, dcl, combo)[-1]
                ends.append((e, combo, dcl))
        far = max(ends, key=lambda t: haversine(end, t[0]))
        print("\nSpread over %d readings (unit variants x declination %s):" % (len(ends), ", ".join("%+.1f" % d for d in decls)))
        lats = [e[0][0] for e in ends]; lons = [e[0][1] for e in ends]
        print("  box  lat %.5f..%.5f  lon %.5f..%.5f" % (min(lats), max(lats), min(lons), max(lons)))
        print("  farthest end point is %.0f m from the main reading (%s, decl %+.1f)" % (haversine(end, far[0]), "/".join(far[1]), far[2]))
        print("  -> search the whole box, not one spot.")
    if a.json:
        print(json.dumps({"path": path}))


# ------------------------------------------------------------------ sun (NOAA solar position equations)
def solar_position(when_utc, lat, lon):
    """Returns (elevation_deg, azimuth_deg, declination_deg). NOAA spreadsheet algorithm."""
    jd = when_utc.timestamp() / 86400.0 + 2440587.5
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
         + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(eps / 2)) ** 2
    l0r = math.radians(l0)
    eqt = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                           - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    minutes = when_utc.hour * 60 + when_utc.minute + when_utc.second / 60
    tst = (minutes + eqt + 4 * lon) % 1440
    ha = tst / 4 - 180 if tst / 4 >= 0 else tst / 4 + 180
    latr, dr, har = math.radians(lat), math.radians(decl), math.radians(ha)
    cos_z = math.sin(latr) * math.sin(dr) + math.cos(latr) * math.cos(dr) * math.cos(har)
    z = math.degrees(math.acos(max(-1, min(1, cos_z))))
    elev = 90 - z
    az = math.degrees(math.atan2(math.sin(har), math.cos(har) * math.sin(latr) - math.tan(dr) * math.cos(latr))) + 180
    return elev, az % 360, decl


def refraction(elev):
    if elev > 85:
        return 0
    te = math.tan(math.radians(elev))
    if elev > 5:
        r = 58.1 / te - 0.07 / te ** 3 + 0.000086 / te ** 5
    elif elev > -0.575:
        r = 1735 + elev * (-518.2 + elev * (103.4 + elev * (-12.79 + elev * 0.711)))
    else:
        r = -20.774 / te
    return r / 3600


def rise_set(day, lat, lon, horizon):
    """Scan the UTC day in 1-minute steps; find where the sun's upper limb crosses the horizon altitude."""
    start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) + dt.timedelta(hours=-lon / 15 - 12)
    prev, events = None, {}
    for k in range(0, 24 * 60 + 1):
        w = start + dt.timedelta(minutes=k)
        el, az, _ = solar_position(w, lat, lon)
        app = el + refraction(el) + 0.2667  # upper limb
        up = app >= horizon
        if prev is not None and up != prev:
            events["rise" if up else "set"] = (w, az)
        prev = up
    return events


def cmd_sun(a):
    if a.events:
        y = a.events
        days = [dt.date(y, 1, 1) + dt.timedelta(d) for d in range(366 if y % 4 == 0 else 365)]
        decs = [solar_position(dt.datetime(d.year, d.month, d.day, 12, tzinfo=dt.timezone.utc), a.lat, a.lon)[2] for d in days]
        found = []
        for i in range(1, len(days)):
            if (decs[i - 1] < 0 <= decs[i]) or (decs[i - 1] >= 0 > decs[i]):
                frac = decs[i - 1] / (decs[i - 1] - decs[i])          # linear interpolation of the crossing
                when = dt.datetime(days[i - 1].year, days[i - 1].month, days[i - 1].day, 12) + dt.timedelta(days=frac)
                found.append(("March equinox" if decs[i] > 0 else "September equinox", when.date(), when))
        imax = max(range(len(days)), key=lambda i: decs[i]); imin = min(range(len(days)), key=lambda i: decs[i])
        found += [("June solstice", days[imax], None), ("December solstice", days[imin], None)]
        found.sort(key=lambda t: t[1])
        print("Solar events %d at %.4f, %.4f (horizon %.1f°); equinox times interpolated (UTC, ~1 h), solstice dates +/-1 day"
              % (y, a.lat, a.lon, a.horizon))
        for name, d, when in found:
            ev = rise_set(d, a.lat, a.lon, a.horizon)
            r, s = ev.get("rise"), ev.get("set")
            print("  %-18s %-17s sunrise az %s   sunset az %s" % (name, when.strftime("%Y-%m-%d %H:%M") if when else d.isoformat(),
                  "%.1f°" % r[1] if r else "-", "%.1f°" % s[1] if s else "-"))
        return
    d = dt.date.fromisoformat(a.date)
    ev = rise_set(d, a.lat, a.lon, a.horizon)
    tz = dt.timezone(dt.timedelta(hours=a.utc_offset))
    print("Sun at %.4f, %.4f on %s, horizon altitude %.1f° (raise it for a mountain skyline)" % (a.lat, a.lon, d, a.horizon))
    for k in ("rise", "set"):
        if k in ev:
            w, az = ev[k]
            print("  sun%-4s %s (UTC%+d)   azimuth %.1f° true" % (k, w.astimezone(tz).strftime("%H:%M"), a.utc_offset, az))
        else:
            print("  sun%-4s none (polar day/night or horizon too high)" % k)


# ------------------------------------------------------------------ align (vs random null)
def best_line(xy, tol):
    """Max number of points within tol metres of a line through any two points."""
    n, best, pair = len(xy), 0, None
    for i in range(n):
        for j in range(i + 1, n):
            (x1, y1), (x2, y2) = xy[i], xy[j]
            dx, dy = x2 - x1, y2 - y1
            L = math.hypot(dx, dy)
            if L == 0:
                continue
            c = sum(1 for (x, y) in xy if abs(dy * (x - x1) - dx * (y - y1)) / L <= tol)
            if c > best:
                best, pair = c, (i, j)
    return best, pair


def cmd_align(a):
    if a.file == "--demo" or a.demo:
        rnd = random.Random(7)
        pts = [(38.0 + rnd.random() * 0.05, -105.0 + rnd.random() * 0.06, "rand%d" % i) for i in range(9)]
        pts += [(38.01 + 0.004 * k, -104.99 + 0.005 * k, "line%d" % k) for k in range(5)]
        print("[demo] 9 random marks + 5 planted on a line")
    else:
        pts = []
        for ln in Path(a.file).read_text().splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                parts = [p.strip() for p in ln.split(",")]
                pts.append((float(parts[0]), float(parts[1]), parts[2] if len(parts) > 2 else str(len(pts) + 1)))
    if len(pts) < 4:
        sys.exit("need at least 4 points")
    origin = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    xy = to_xy(pts, origin)
    obs, pair = best_line(xy, a.tol)
    xs, ys = [p[0] for p in xy], [p[1] for p in xy]
    rnd = random.Random(a.seed)
    null = []
    for _ in range(a.trials):
        sim = [(rnd.uniform(min(xs), max(xs)), rnd.uniform(min(ys), max(ys))) for _ in xy]
        null.append(best_line(sim, a.tol)[0])
    p = (1 + sum(1 for v in null if v >= obs)) / (a.trials + 1)
    mean_null = sum(null) / len(null)
    i, j = pair
    on_line = [pts[k][2] for k in range(len(pts))
               if abs((xy[j][1] - xy[i][1]) * (xy[k][0] - xy[i][0]) - (xy[j][0] - xy[i][0]) * (xy[k][1] - xy[i][1]))
               / math.hypot(xy[j][0] - xy[i][0], xy[j][1] - xy[i][1]) <= a.tol]
    print("Points: %d   tolerance: %g m   null: %d random layouts in the same bounding box" % (len(pts), a.tol, a.trials))
    print("Best line holds %d points: %s   (bearing %.1f° true)" % (obs, ", ".join(on_line), bearing(pts[i], pts[j])))
    print("Random layouts average %.2f on their best line; p = %.4f" % (mean_null, p))
    if p < 0.01:
        v = "REAL ALIGNMENT (unlikely by chance). Next: ask why: trail, survey line, ridge, fault, or design?"
    elif p < 0.05:
        v = "SUGGESTIVE (weak evidence). Add marks found by a method blind to the hypothesis."
    else:
        v = "NOT DISTINGUISHABLE FROM CHANCE. Marks line up this well at random; don't build on it."
    print("Verdict:", v)
    print("Caveat: a uniform box is a generous null. Marks cluster on trails and ridges; a terrain-aware null is stricter.")


# ------------------------------------------------------------------ grade summary
def cmd_grade(a):
    f = Path(__file__).resolve().parent.parent / "treasure" / "data" / "findings.json"
    rows = [r for r in json.loads(f.read_text()).get("findings", []) if r.get("case_id") == a.case]
    if not rows:
        sys.exit("no findings for case %r in %s" % (a.case, f))
    order = "ABCDEX"
    counts = {g: sum(1 for r in rows if r.get("grade") == g) for g in order}
    print("Case %s: %d findings   %s" % (a.case, len(rows), "  ".join("%s:%d" % (g, c) for g, c in counts.items() if c)))
    for r in sorted(rows, key=lambda r: order.index(r.get("grade", "E"))):
        print("  [%s] %-24s %s" % (r.get("grade"), r.get("agent", "?"), r.get("claim", "")[:110]))
    weakest = [r for r in rows if r.get("grade") in ("D", "E", "X")]
    if weakest:
        print("Weakest links to work on: %d (grades D/E/X)" % len(weakest))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    u = sp.add_parser("units", help="convert old Spanish and survey units"); u.add_argument("value", type=float); u.add_argument("unit")
    w = sp.add_parser("walk", help="walk a waybill from a start point")
    w.add_argument("--start", required=True, help="lat,lon (WGS84)")
    w.add_argument("--step", action="append", required=True, help="BEARING:DISTANCE:UNIT (repeat)")
    w.add_argument("--declination", type=float, default=0.0, help="degrees east of true north for the document's year")
    w.add_argument("--vary", action="store_true", help="show the spread over unit variants and declination +/- spread")
    w.add_argument("--decl-spread", type=float, default=2.0)
    w.add_argument("--json", action="store_true")
    s = sp.add_parser("sun", help="sunrise/sunset azimuths, or a year's equinoxes and solstices")
    s.add_argument("--lat", type=float, required=True); s.add_argument("--lon", type=float, required=True)
    s.add_argument("--date", default=dt.date.today().isoformat()); s.add_argument("--events", type=int)
    s.add_argument("--horizon", type=float, default=0.0, help="local horizon altitude in degrees")
    s.add_argument("--utc-offset", type=int, default=-7, help="hours; Colorado is -7 (MST) or -6 (MDT)")
    al = sp.add_parser("align", help="do mapped marks line up beyond chance?")
    al.add_argument("file", nargs="?", default="--demo"); al.add_argument("--demo", action="store_true")
    al.add_argument("--tol", type=float, default=30.0, help="metres off-line still counted")
    al.add_argument("--trials", type=int, default=1000); al.add_argument("--seed", type=int, default=1)
    g = sp.add_parser("grade", help="summarize a case's findings"); g.add_argument("case")
    a = ap.parse_args()
    {"units": cmd_units, "walk": cmd_walk, "sun": cmd_sun, "align": cmd_align, "grade": cmd_grade}[a.cmd](a)


if __name__ == "__main__":
    main()
