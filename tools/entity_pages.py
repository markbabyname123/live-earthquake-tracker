#!/usr/bin/env python3
"""Programmatic, pre-rendered pages for Live Earthquake Tracker (Dec 12, 2026), run by tools/sitekit.py build after the daily USGS snapshot refresh.
Reads the FALLBACK snapshot (USGS feeds) baked into index.html and writes earthquakes/ (hub, U.S. states, countries, map regions).
The set of place pages is kept in data/quake_places.json so a page, once created, is rebuilt on every later run (never dropped).
Also pre-renders the home page stat cards, region cards and recent-quake list into static HTML (the live USGS feed still loads in the browser)."""
import json, os, re, shutil, html, datetime
E = lambda s: html.escape(str(s), quote=True)
SC = "<" + "/script>"

def slug(s):
    s = str(s).lower().replace("&", " and ").replace("'", "").replace("\u2019", "").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

CSS = """<style>:root{--bg:#f6f7f9;--card:#fff;--ink:#16202c;--mut:#5a6676;--line:#dde2ea;--acc:#1f4e8c}@media(prefers-color-scheme:dark){:root{--bg:#10151c;--card:#18202a;--ink:#e9eef4;--mut:#9eabba;--line:#2b3644;--acc:#8fb6ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}header.top,main{max-width:900px;margin:0 auto;padding:16px 18px 0}header.top a{color:var(--ink);font-weight:800;text-decoration:none;font-size:18px}
h1{font-size:clamp(26px,4.5vw,38px);line-height:1.15;margin:14px 0 8px}h2{font-size:20px;margin:26px 0 8px}h3{font-size:16px;margin:16px 0 4px}a{color:var(--acc)}.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:14px 0}
.big{font-size:clamp(30px,6vw,44px);font-weight:800;margin:4px 0}.mut{color:var(--mut)}.crumb{font-size:14px;color:var(--mut)}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);font-size:14px}.tw{overflow-x:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}.st{background:var(--bg);border-radius:12px;padding:10px 12px}.st b{display:block;font-size:20px}.links a{display:inline-block;margin:0 12px 6px 0}.btn{display:inline-block;background:var(--acc);color:#fff;text-decoration:none;font-weight:700;border-radius:10px;padding:10px 16px}@media(prefers-color-scheme:dark){.btn{color:#0b1220}}</style>"""

def page(site, title, body, ld, head_extra=""):
    lds = "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + SC for x in ld)
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<meta name="color-scheme" content="light dark">\n'
            "<title>" + E(title) + "</title>\n" + CSS + lds + head_extra + '\n</head><body>\n<header class="top"><a href="/">' + E(site) + "</a></header>\n<main>\n" + body + "\n</main>\n</body></html>\n")

def crumbs(base, items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": base + u} for i, (n, u) in enumerate(items)]}
def faqld(faq):
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
def faqhtml(faq): return "<h2>Questions</h2>" + "".join("<h3>" + E(q) + "</h3><p>" + E(a) + "</p>" for q, a in faq)
def table(hdr, rows): return '<div class="tw"><table><tr>' + "".join("<th>" + h + "</th>" for h in hdr) + "</tr>" + "".join("<tr>" + "".join("<td>" + c + "</td>" for c in r) + "</tr>" for r in rows) + "</table></div>"

class Out:
    def __init__(self, root): self.root, self.items = root, []
    def write(self, rel, content, desc):
        path = os.path.join(self.root, rel); os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(content); self.items.append((rel, desc))

def fill(h, id_, inner):
    pat = re.compile(r'(id="%s"[^>]*>)(?:<!--PR-->.*?<!--/PR-->)?' % id_, re.S)
    if not pat.search(h): raise SystemExit("prerender target missing: " + id_)
    return pat.sub(lambda m0: m0.group(1) + "<!--PR-->" + inner + "<!--/PR-->", h, count=1)

def block(h, anchor, inner):
    """Insert or refresh a static HTML block (<!--SEO:LINKS:START-->...END) just before anchor."""
    a, b = "<!--SEO:LINKS:START-->", "<!--SEO:LINKS:END-->"
    if a in h: i = h.index(a); j = h.index(b) + len(b); return h[:i] + a + inner + b + h[j:]
    if anchor not in h: raise SystemExit("links anchor missing: " + anchor)
    return h.replace(anchor, a + inner + b + "\n" + anchor, 1)


# ---------------- Live Earthquake Tracker (USGS) ----------------
US_STATES = ["Alabama","Alaska","Arizona","Arkansas","California","Colorado","Connecticut","Delaware","Florida","Georgia","Hawaii","Idaho","Illinois","Indiana","Iowa","Kansas","Kentucky","Louisiana","Maine","Maryland","Massachusetts","Michigan","Minnesota","Mississippi","Missouri","Montana","Nebraska","Nevada","New Hampshire","New Jersey","New Mexico","New York","North Carolina","North Dakota","Ohio","Oklahoma","Oregon","Pennsylvania","Rhode Island","South Carolina","South Dakota","Tennessee","Texas","Utah","Vermont","Virginia","Washington","West Virginia","Wisconsin","Wyoming","Puerto Rico","U.S. Virgin Islands","Guam"]
BASE_US = ["Alaska", "California", "Hawaii", "Nevada", "Washington", "Oregon", "Idaho", "Montana", "Wyoming", "Utah", "Oklahoma", "Texas", "New Mexico", "Puerto Rico"]
ALIAS = {"CA": "California", "MX": "Mexico", "B.C., MX": "Mexico"}

def place_key(p):
    tail = p.split(", ")[-1].strip() if ", " in p else p.strip()
    tail = ALIAS.get(tail, tail)
    if not tail or tail[0].islower() or re.search(r"region|Ridge|Rise|Peninsula|Sea$|Ocean", tail): return None
    return tail

def t_utc(ms): return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%b %-d, %H:%M UTC")
def d_utc(ms): return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%b %-d, %Y")

def load(root):
    h = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    i = h.index("var FALLBACK = ") + len("var FALLBACK = ")
    fb, _ = json.JSONDecoder().raw_decode(h[i:])
    regs = [{"id": m.group(1), "name": m.group(2), "box": [float(x) for x in m.group(3).split(",")]} for m in re.finditer(r'\{id:"(\w+)",name:"([^"]+)",box:\[([-\d.,]+)\]\}', h)]
    return h, fb, regs

def in_box(q, b): return b[0] <= q["lng"] <= b[2] and b[1] <= q["lat"] <= b[3]
def in_region(q, r, regs):
    if r["id"] == "usa":
        ak = next(x for x in regs if x["id"] == "alaska"); hi = next(x for x in regs if x["id"] == "hawaii")
        return in_box(q, ak["box"]) or in_box(q, hi["box"]) or (-125 <= q["lng"] <= -66 and 24 <= q["lat"] <= 50)
    return in_box(q, r["box"])

def level(qs):
    if not qs: return "Quiet"
    mx = max(q["mag"] for q in qs); rank = {"green": 1, "yellow": 2, "orange": 3, "red": 4}
    worst = max([rank.get(q.get("alert") or "", 0) for q in qs] + [0]); tsu = any(q.get("tsunami") for q in qs)
    return "High" if mx >= 6 or worst >= 3 else "Elevated" if mx >= 5 or worst >= 2 or tsu else "Moderate" if mx >= 4 else "Low"

def qtable(qs, limit=40):
    rows = [["<b>M%.1f</b>" % q["mag"], '<a href="%s" rel="nofollow noopener">%s</a>' % (E(q.get("url") or "https://earthquake.usgs.gov/"), E(q["place"])), t_utc(q["time"]), "%d km" % round(q["depth"] or 0),
             E(("PAGER " + q["alert"]) if q.get("alert") else "") + (" Tsunami flag" if q.get("tsunami") else "") + ((" %s felt" % format(q["felt"], ",")) if q.get("felt") else "")] for q in qs[:limit]]
    return table(["Mag", "Location (USGS)", "Time", "Depth", "Notes"], rows) if rows else ""

def generate(root, cfg):
    h, FB, REGS = load(root)
    base = cfg["site_url"].rstrip("/"); site = cfg["name"]; gen = FB["generated"]; asof = t_utc(gen)
    Q = sorted(FB["quakes"], key=lambda q: -q["time"]); SIG = FB.get("sig", [])
    src = "Source: U.S. Geological Survey (USGS) real-time earthquake feeds (M2.5+ past 7 days and significant earthquakes past 30 days), snapshot of %s, rebuilt daily. Magnitudes and locations are preliminary and can be revised by USGS. For warnings, follow your local emergency agency." % asof
    srcp = '<p class="mut" style="font-size:13px">' + E(src) + ' <a href="https://earthquake.usgs.gov/earthquakes/map/">USGS map</a></p>'
    # persistent page set: once a place gets a page it keeps it on every later build
    pp = os.path.join(root, "data", "quake_places.json")
    known = json.load(open(pp)) if os.path.exists(pp) else {"us": [], "world": []}
    cnt = {}
    for q in Q:
        k = place_key(q["place"])
        if k: cnt[k] = cnt.get(k, 0) + 1
    us = sorted(set(known["us"]) | set(BASE_US) | {k for k in cnt if k in US_STATES})
    world = sorted(set(known["world"]) | {k for k, v in cnt.items() if k not in US_STATES and v >= 3})
    os.makedirs(os.path.dirname(pp), exist_ok=True)
    json.dump({"us": us, "world": world}, open(pp, "w"), indent=1)
    d = os.path.join(root, "earthquakes")
    if os.path.isdir(d): shutil.rmtree(d)
    out = Out(root)
    day = [q for q in Q if q["time"] >= gen - 86400000]
    def summary(qs):
        dd = [q for q in qs if q["time"] >= gen - 86400000]; st = max(qs, key=lambda q: q["mag"]) if qs else None
        return dd, st, len([q for q in qs if q["mag"] >= 4]), len([q for q in qs if q["mag"] >= 5])
    def place_page(name, kind, rel, crumb_name):
        qs = [q for q in Q if place_key(q["place"]) == name]; sg = [q for q in SIG if place_key(q["place"]) == name]
        dd, st, m4, m5 = summary(qs)
        where = name if kind == "world" else name
        title = ("Earthquakes in %s Today & This Week: %d M2.5+ in 7 Days (USGS)" % (where, len(qs))) if qs else ("Earthquakes in %s: Recent Activity (USGS Live)" % where)
        desc = (("%d magnitude 2.5+ earthquakes in %s in the past 7 days (%d in the last 24 hours), strongest M%.1f %s. USGS data, snapshot %s." % (len(qs), where, len(dd), st["mag"], st["place"], asof)) if qs else
                ("No magnitude 2.5+ earthquakes were reported in %s in the 7 days to %s. Live USGS map and the latest quakes nearby." % (where, asof)))
        faq = [("Was there an earthquake in %s today?" % where, (("Yes. USGS reported %d magnitude 2.5+ earthquakes in %s in the 24 hours to %s%s." % (len(dd), where, asof, (", the strongest M%.1f %s" % (max(dd, key=lambda q: q["mag"])["mag"], max(dd, key=lambda q: q["mag"])["place"])) if dd else "")) if dd else
                 "USGS reported no magnitude 2.5+ earthquakes in %s in the 24 hours to %s. Smaller quakes may not appear in this feed; open the live map for the latest." % (where, asof))),
               ("How many earthquakes has %s had this week?" % where, "%d at magnitude 2.5 or higher in the 7 days to %s, including %d of M4.0+ and %d of M5.0+ (USGS)." % (len(qs), asof, m4, m5))]
        if st: faq.append(("What was the strongest earthquake in %s this week?" % where, "M%.1f, %s, on %s at a depth of about %d km (USGS)." % (st["mag"], st["place"], t_utc(st["time"]), round(st["depth"] or 0))))
        body = ('<p class="crumb"><a href="/earthquakes/">Earthquakes by place</a> \u203a %s</p><h1>Earthquakes in %s</h1>' % (E(crumb_name), E(where)) +
                '<div class="grid"><div class="st">Past 24 hours<b>%d</b><span class="mut">M2.5+</span></div><div class="st">Past 7 days<b>%d</b><span class="mut">M2.5+</span></div><div class="st">Strongest this week<b>%s</b><span class="mut">%s</span></div><div class="st">M4.0+ this week<b>%d</b><span class="mut">activity: %s</span></div></div>' % (len(dd), len(qs), ("M%.1f" % st["mag"]) if st else "\u2014", E(st["place"]) if st else "none reported", m4, level(qs)) +
                ("<h2>Recent earthquakes in %s</h2>" % E(where) + qtable(qs) if qs else "<p>No magnitude 2.5+ earthquakes in %s in this 7-day USGS snapshot.</p>" % E(where)) +
                (("<h2>Significant earthquakes this month</h2>" + qtable(sg)) if sg else "") +
                '<p><a class="btn" href="/">Open the live USGS map (updates every 60 s)</a></p>' + faqhtml(faq) + srcp)
        out.write(rel, page(site, title, body, [faqld(faq), crumbs(base, [("Earthquakes by place", "/earthquakes/"), (crumb_name, "/" + rel[:-len("index.html")])])]), desc)
    for s in us: place_page(s, "us", "earthquakes/us/%s/index.html" % slug(s), s)
    for w in world: place_page(w, "world", "earthquakes/world/%s/index.html" % slug(w), w)
    # region pages (same boxes as the live map's region filter)
    for r in REGS:
        qs = [q for q in Q if in_region(q, r, REGS)]; sg = [q for q in SIG if in_region(q, r, REGS)]; dd, st, m4, m5 = summary(qs)
        title = "%s Earthquakes Today: %d M2.5+ This Week, Activity %s (USGS)" % (r["name"], len(qs), level(qs))
        desc = "%d magnitude 2.5+ earthquakes in %s in the past 7 days (%d in 24 hours)%s. Live USGS data, snapshot %s." % (len(qs), r["name"], len(dd), (", strongest M%.1f %s" % (st["mag"], st["place"])) if st else "", asof)
        faq = [("How many earthquakes hit %s this week?" % r["name"], "%d at M2.5+ in the 7 days to %s: %d in the last 24 hours, %d of M4.0+ and %d of M5.0+ (USGS)." % (len(qs), asof, len(dd), m4, m5)),
               ("What does the %s activity level mean?" % r["name"], "This site rates activity from the strongest quake, USGS PAGER alerts and tsunami flags in the past week: Low (under M4), Moderate (M4+), Elevated (M5+, a yellow alert or a tsunami flag) or High (M6+ or an orange/red alert). This week: %s." % level(qs))]
        body = ('<p class="crumb"><a href="/earthquakes/">Earthquakes by place</a> \u203a %s</p><h1>%s earthquakes</h1>' % (E(r["name"]), E(r["name"])) +
                '<p class="mut">Region boundaries are the same latitude/longitude box the live map uses for its region filter, so counts can differ slightly from the state and country pages.</p>' +
                '<div class="grid"><div class="st">Past 24 hours<b>%d</b></div><div class="st">Past 7 days<b>%d</b></div><div class="st">Strongest<b>%s</b><span class="mut">%s</span></div><div class="st">Activity<b>%s</b><span class="mut">%d M5.0+</span></div></div>' % (len(dd), len(qs), ("M%.1f" % st["mag"]) if st else "\u2014", E(st["place"]) if st else "", level(qs), m5) +
                ("<h2>Recent earthquakes</h2>" + qtable(qs) if qs else "<p>No magnitude 2.5+ earthquakes in this region in the 7-day snapshot.</p>") + (("<h2>Significant this month</h2>" + qtable(sg)) if sg else "") +
                '<p><a class="btn" href="/">Open the live map</a></p>' + faqhtml(faq) + srcp)
        out.write("earthquakes/region/%s/index.html" % slug(r["name"]), page(site, title, body, [faqld(faq), crumbs(base, [("Earthquakes by place", "/earthquakes/"), (r["name"], "/earthquakes/region/%s/" % slug(r["name"]))])]), desc)
    # hub
    def lst(names, pre): return " \u00b7 ".join('<a href="/earthquakes/%s/%s/">%s</a> (%d)' % (pre, slug(n), E(n), cnt.get(n, 0)) for n in names)
    body = ("<h1>Earthquakes by place</h1><p>USGS magnitude 2.5+ earthquakes in the 7 days to %s: <b>%d</b> worldwide, %d in the last 24 hours.</p>" % (asof, len(Q), len(day)) +
            "<h2>By region</h2>" + table(["Region", "7 days", "24 hours", "Strongest", "Activity"], [['<a href="/earthquakes/region/%s/">%s</a>' % (slug(r["name"]), E(r["name"])), str(len(qs)), str(len([q for q in qs if q["time"] >= gen - 86400000])), ("M%.1f" % max(q["mag"] for q in qs)) if qs else "\u2014", level(qs)] for r in REGS for qs in [[q for q in Q if in_region(q, r, REGS)]]]) +
            '<h2>U.S. states and territories</h2><p class="links">' + lst(us, "us") + '</p><h2>Countries and areas</h2><p class="links">' + lst(world, "world") + "</p>" +
            "<h2>Strongest this week</h2>" + qtable(sorted(Q, key=lambda q: -q["mag"]), 15) + srcp)
    out.write("earthquakes/index.html", page(site, "Earthquakes by State, Country & Region This Week (USGS M2.5+)", body, [crumbs(base, [("Earthquakes by place", "/earthquakes/")])]),
              "Recent magnitude 2.5+ earthquakes by U.S. state, country and region from USGS: %d worldwide in the 7 days to %s." % (len(Q), asof))
    prerender_home(root, h, FB, Q, SIG, REGS, us, world, cnt, gen, day)
    return out.items

def prerender_home(root, h, FB, Q, SIG, REGS, us, world, cnt, gen, day):
    st = max(Q, key=lambda q: q["mag"]) if Q else None
    h = fill(h, "stDay", str(len(day))); h = fill(h, "stWeek", str(len(Q)))
    h = fill(h, "stStrong", ("M%.1f" % st["mag"]) if st else "\u2014")
    h = fill(h, "stStrongL", E("Strongest this week \u2014 " + st["place"]) if st else "Strongest this week")
    h = fill(h, "stM5", str(len([q for q in Q if q["mag"] >= 5]))); h = fill(h, "stSig", str(len(SIG)))
    h = fill(h, "listSub", E("Magnitude 2.5+ \u00b7 past 7 days \u00b7 newest first \u00b7 USGS snapshot %s (the live feed loads in your browser)" % t_utc(gen)))
    h = fill(h, "quakeList", "".join('<div class="qrow"><span class="mag"><span>MAG</span><b>%.1f</b></span><span class="qmain"><span class="qplace">%s</span><div class="qmeta">%s \u00b7 depth %d km</div></span></div>' % (q["mag"], E(q["place"]), t_utc(q["time"]), round(q["depth"] or 0)) for q in Q[:30]))
    h = fill(h, "regions", "".join('<a class="region" href="/earthquakes/region/%s/"><span class="rname">%s <span class="level">%s</span></span><div class="rmeta"><b>%d</b> quakes this week</div></a>' % (slug(r["name"]), E(r["name"]), level(qs), len(qs)) for r in REGS for qs in [[q for q in Q if in_region(q, r, REGS)]]))
    links = ('<section class="card" aria-label="Earthquakes by place"><h2>Earthquakes by state, country and region</h2><p class="sub">Each page lists this week\'s USGS M2.5+ quakes, the strongest event and significant quakes this month. <a href="/earthquakes/">All places</a></p>'
             '<p style="line-height:2"><b>U.S.:</b> ' + " \u00b7 ".join('<a href="/earthquakes/us/%s/">%s</a>' % (slug(n), E(n)) for n in us) + "</p>"
             '<p style="line-height:2"><b>World:</b> ' + " \u00b7 ".join('<a href="/earthquakes/world/%s/">%s</a>' % (slug(n), E(n)) for n in world) + "</p>"
             '<p style="line-height:2"><b>Regions:</b> ' + " \u00b7 ".join('<a href="/earthquakes/region/%s/">%s</a>' % (slug(r["name"]), E(r["name"])) for r in REGS) + "</p></section>\n  ")
    h = block(h, "<footer>", links)
    open(os.path.join(root, "index.html"), "w", encoding="utf-8").write(h)
