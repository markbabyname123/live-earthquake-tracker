#!/usr/bin/env python3
"""Refresh the fallback snapshot in index.html from the keyless USGS GeoJSON feeds.
Visitors' browsers load the live USGS feed directly (every 60 s); this snapshot is only shown if that fails."""
import datetime
from datautil import fetch_json, read, write, region, js_var, set_data_date, status, warn

def conv(f):
    p, g = f["properties"], f["geometry"]["coordinates"]
    if p.get("mag") is None: return None
    return {"id": f["id"], "mag": round(p["mag"], 1), "place": p.get("place") or "Unknown location", "time": p["time"], "url": p.get("url"),
            "alert": p.get("alert"), "tsunami": p.get("tsunami", 0), "felt": p.get("felt"), "sig": p.get("sig"), "status": p.get("status"),
            "lng": round(g[0], 3), "lat": round(g[1], 3), "depth": round(g[2], 1) if g[2] is not None else 0}

def main():
    try:
        wk = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson")
        sg = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson")
    except Exception as e:
        warn(f"USGS unavailable, keeping current snapshot: {e}"); status(result="skipped", reason=str(e)[:200]); return
    quakes = [q for q in (conv(f) for f in wk["features"]) if q]
    sig = [q for q in (conv(f) for f in sg["features"]) if q]
    if len(quakes) < 50:
        warn("USGS returned too few quakes; keeping snapshot"); status(result="skipped", reason="too few"); return
    data = {"generated": wk["metadata"]["generated"], "quakes": quakes, "sig": sig}
    html = region(read(), "FALLBACK", js_var("FALLBACK", data))
    write(html)
    set_data_date(datetime.datetime.fromtimestamp(data["generated"] / 1000, datetime.timezone.utc).strftime("%Y-%m-%d"))
    status(result="updated", quakes=len(quakes), significant=len(sig))

if __name__ == "__main__":
    main()
