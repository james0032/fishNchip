#!/usr/bin/env python3
"""
Interactive dashboard server for Fishnote site consensus data.

Features:
- Main dashboard: Leaflet map with clustered pins + Chart.js time chart
- Site detail page: ID card with all fields, local map, editable refinement form
- Backend: saves refinements to refinements.json

Usage: python3 dashboard.py
       Opens http://localhost:8050 in browser
"""

import csv
import json
import re
import threading
import webbrowser
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

PORT = 8050
BASE_DIR = Path(__file__).parent
INPUT = BASE_DIR / "sites_deduce.tsv"
REFINEMENTS_FILE = BASE_DIR / "refinements.json"

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}

# Global site data loaded at startup
SITES = []
SITES_BY_ID = {}


def parse_date(s):
    if not s or not s.strip():
        return None
    s = s.strip()
    s = re.sub(r"^(\d{1,2})-\d{1,2}\s", r"\1 ", s)
    m = re.match(r"(\d{1,2})\s+(\w+)\.?\s+(\d{4})", s)
    if m:
        day, mon, year = int(m.group(1)), m.group(2).lower().rstrip("."), int(m.group(3))
        if mon in MONTH_MAP:
            try:
                return datetime(year, MONTH_MAP[mon], day).strftime("%Y-%m-%d")
            except ValueError:
                pass
    m = re.match(r"(\w+)\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if m:
        mon, day, year = m.group(1).lower().rstrip("."), int(m.group(2)), int(m.group(3))
        if mon in MONTH_MAP:
            try:
                return datetime(year, MONTH_MAP[mon], day).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def load_sites():
    global SITES, SITES_BY_ID
    with open(INPUT) as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = list(reader)
    for r in rows:
        # Original coordinates
        lat_orig_s = r.get("latitude", "")
        lon_orig_s = r.get("longitude", "")
        try:
            lat_orig = float(lat_orig_s) if lat_orig_s else None
            lon_orig = float(lon_orig_s) if lon_orig_s else None
        except ValueError:
            lat_orig = lon_orig = None

        # Deduced coordinates (preferred for display)
        lat_ded_s = r.get("latitude_deduced", "")
        lon_ded_s = r.get("longitude_deduced", "")
        try:
            lat_ded = float(lat_ded_s) if lat_ded_s else None
            lon_ded = float(lon_ded_s) if lon_ded_s else None
        except ValueError:
            lat_ded = lon_ded = None

        # Use deduced coords if available, else original
        lat = lat_ded if lat_ded is not None else lat_orig
        lon = lon_ded if lon_ded is not None else lon_orig
        has_coords = lat is not None and lon is not None

        geocode_source = r.get("geocode_source", "")
        geocode_confidence = r.get("geocode_confidence", "")
        state_norm = r.get("state_normalized", r.get("state", ""))

        site = {
            "site_id": r.get("site_id", ""),
            "lat": lat,
            "lon": lon,
            "lat_original": lat_orig,
            "lon_original": lon_orig,
            "has_coords": has_coords,
            "geocode_source": geocode_source,
            "geocode_confidence": geocode_confidence,
            "locality": r.get("locality", ""),
            "county": r.get("county", ""),
            "state": state_norm,
            "country": r.get("country", ""),
            "date_raw": r.get("date", ""),
            "date_iso": parse_date(r.get("date", "")),
        }
        SITES.append(site)
        SITES_BY_ID[site["site_id"]] = site


def esc(s):
    """HTML-escape a string."""
    if s is None:
        return ""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def build_dashboard_html():
    sites_json = json.dumps(SITES)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Fishnote Site Dashboard</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css" />
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css" />
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #1a1a2e; color: #e0e0e0; }}
#header {{ background: #16213e; padding: 10px 20px; display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid #0f3460; }}
#header h1 {{ font-size: 18px; color: #e94560; }}
#header .stats {{ font-size: 13px; color: #a0a0a0; }}
#map-container {{ height: 60vh; position: relative; }}
#map {{ height: 100%; width: 100%; }}
#chart-container {{ height: 35vh; padding: 10px 20px; background: #16213e; border-top: 2px solid #0f3460; }}
#controls {{ display: flex; align-items: center; gap: 15px; margin-bottom: 8px; flex-wrap: wrap; }}
#controls label {{ font-size: 13px; color: #a0a0a0; }}
#controls input[type="date"] {{ background: #0f3460; border: 1px solid #533483; color: #e0e0e0; padding: 4px 8px; border-radius: 4px; font-size: 13px; }}
#controls button {{ background: #e94560; border: none; color: white; padding: 5px 12px; border-radius: 4px; cursor: pointer; font-size: 13px; }}
#controls button:hover {{ background: #c73650; }}
#controls .info {{ font-size: 12px; color: #777; margin-left: auto; }}
#chart-wrapper {{ height: calc(100% - 40px); }}
canvas {{ width: 100% !important; }}
.leaflet-popup-content-wrapper {{ background: #16213e; color: #e0e0e0; border-radius: 8px; }}
.leaflet-popup-tip {{ background: #16213e; }}
.leaflet-popup-content {{ font-size: 13px; line-height: 1.5; }}
.leaflet-popup-content b {{ color: #e94560; }}
.site-popup .field {{ margin: 2px 0; }}
.site-popup .label {{ color: #888; font-size: 11px; text-transform: uppercase; }}
.custom-pin {{ width: 24px; height: 36px; position: relative; }}
.custom-pin .pin-head {{ width: 24px; height: 24px; background: #e94560; border-radius: 50% 50% 50% 0; transform: rotate(-45deg); border: 2px solid #fff; box-shadow: 0 2px 5px rgba(0,0,0,0.4); }}
.custom-pin .pin-dot {{ width: 8px; height: 8px; background: #fff; border-radius: 50%; position: absolute; top: 8px; left: 8px; }}
#legend {{ position: absolute; bottom: 20px; right: 20px; background: rgba(22,33,62,0.92); border-radius: 8px; padding: 10px 14px; z-index: 1000; font-size: 12px; border: 1px solid #0f3460; }}
#legend .legend-title {{ font-weight: 600; margin-bottom: 6px; color: #e0e0e0; }}
#legend .legend-item {{ display: flex; align-items: center; gap: 8px; margin: 4px 0; }}
#legend .legend-dot {{ width: 14px; height: 14px; border-radius: 50%; border: 2px solid #fff; flex-shrink: 0; }}
.marker-cluster-small {{ background-color: rgba(233, 69, 96, 0.4) !important; }}
.marker-cluster-small div {{ background-color: rgba(233, 69, 96, 0.7) !important; color: #fff !important; }}
.marker-cluster-medium {{ background-color: rgba(15, 52, 96, 0.5) !important; }}
.marker-cluster-medium div {{ background-color: rgba(15, 52, 96, 0.8) !important; color: #fff !important; }}
.marker-cluster-large {{ background-color: rgba(83, 52, 131, 0.5) !important; }}
.marker-cluster-large div {{ background-color: rgba(83, 52, 131, 0.8) !important; color: #fff !important; }}
</style>
</head>
<body>
<div id="header">
  <h1>Fishnote Collection Sites</h1>
  <div class="stats" id="stats"></div>
</div>
<div id="map-container">
  <div id="map"></div>
  <div id="legend">
    <div class="legend-title">Geocode Confidence</div>
    <div class="legend-item"><div class="legend-dot" style="background:#e94560"></div> High</div>
    <div class="legend-item"><div class="legend-dot" style="background:#f0a500"></div> Medium</div>
    <div class="legend-item"><div class="legend-dot" style="background:#888888"></div> Low / None</div>
  </div>
</div>
<div id="chart-container">
  <div id="controls">
    <label>From: <input type="date" id="date-from"></label>
    <label>To: <input type="date" id="date-to"></label>
    <button id="apply-btn">Apply</button>
    <button id="reset-btn">Reset</button>
    <span class="info">Drag on chart to zoom | Click pin to open detail card</span>
  </div>
  <div id="chart-wrapper"><canvas id="timeChart"></canvas></div>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3.0.0/dist/chartjs-adapter-date-fns.bundle.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-zoom@2.0.1/dist/chartjs-plugin-zoom.min.js"></script>
<script>
const SITES = {sites_json};
const map = L.map('map').setView([35.5, -80], 5);
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
  maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
}}).addTo(map);

function createPinIcon(color = '#e94560') {{
  return L.divIcon({{
    className: 'custom-pin-wrapper',
    html: `<div class="custom-pin"><div class="pin-head" style="background:${{color}}"></div><div class="pin-dot"></div></div>`,
    iconSize: [24, 36], iconAnchor: [12, 36], popupAnchor: [0, -36]
  }});
}}

const CONFIDENCE_COLORS = {{ high: '#e94560', medium: '#f0a500', low: '#888888', none: '#888888', '': '#888888' }};
const pinIcons = {{}};
Object.entries(CONFIDENCE_COLORS).forEach(([k, c]) => {{ pinIcons[k] = createPinIcon(c); }});

const clusterGroup = L.markerClusterGroup({{
  maxClusterRadius: 40, spiderfyOnMaxZoom: true, showCoverageOnHover: false, zoomToBoundsOnClick: true
}});

const markers = [];
const sitesWithCoords = SITES.filter(s => s.has_coords && s.lat !== null && s.lon !== null);
const sitesWithDates = SITES.filter(s => s.date_iso);

sitesWithCoords.forEach(site => {{
  const conf = site.geocode_confidence || '';
  const icon = pinIcons[conf] || pinIcons[''];
  const marker = L.marker([site.lat, site.lon], {{ icon }});
  const srcLabel = site.geocode_source ? site.geocode_source.replace(/_/g, ' ') : 'unknown';
  const confLabel = conf || 'unknown';
  marker.bindTooltip(
    `<b>${{site.site_id}}</b><br>${{site.locality.substring(0, 60)}}...<br><span style="color:#aaa;font-size:11px">${{srcLabel}} &middot; ${{confLabel}}</span>`,
    {{ direction: 'top', offset: [0, -36] }}
  );
  marker.on('click', () => {{
    window.location.href = '/site/' + encodeURIComponent(site.site_id);
  }});
  marker.siteData = site;
  markers.push(marker);
  clusterGroup.addLayer(marker);
}});

map.addLayer(clusterGroup);
if (markers.length > 0) {{
  const bounds = L.latLngBounds(markers.map(m => m.getLatLng()));
  map.fitBounds(bounds.pad(0.1));
}}

const totalSites = SITES.length;
const mappedSites = sitesWithCoords.length;
const datedSites = sitesWithDates.length;
const deducedSites = SITES.filter(s => s.geocode_source && s.geocode_source !== 'original_validated' && s.geocode_source !== 'original_unvalidated' && s.has_coords).length;
document.getElementById('stats').textContent =
  `${{totalSites}} sites total | ${{mappedSites}} mapped (${{deducedSites}} geocoded) | ${{datedSites}} with dates`;

function aggregateByMonth(sites) {{
  const counts = {{}};
  sites.forEach(s => {{
    if (!s.date_iso) return;
    const ym = s.date_iso.substring(0, 7);
    counts[ym] = (counts[ym] || 0) + 1;
  }});
  const sorted = Object.keys(counts).sort();
  return {{ labels: sorted.map(ym => ym + '-15'), data: sorted.map(ym => counts[ym]), yearMonths: sorted }};
}}

const agg = aggregateByMonth(SITES);
const ctx = document.getElementById('timeChart').getContext('2d');
const timeChart = new Chart(ctx, {{
  type: 'bar',
  data: {{
    labels: agg.labels,
    datasets: [{{ label: 'Samples per month', data: agg.data,
      backgroundColor: 'rgba(233, 69, 96, 0.7)', borderColor: 'rgba(233, 69, 96, 1)',
      borderWidth: 1, borderRadius: 2 }}]
  }},
  options: {{
    responsive: true, maintainAspectRatio: false,
    scales: {{
      x: {{ type: 'time', time: {{ unit: 'month', tooltipFormat: 'MMM yyyy',
        displayFormats: {{ month: 'MMM yyyy', quarter: 'MMM yyyy', year: 'yyyy' }} }},
        ticks: {{ color: '#a0a0a0', maxRotation: 45 }}, grid: {{ color: 'rgba(255,255,255,0.05)' }} }},
      y: {{ beginAtZero: true, ticks: {{ color: '#a0a0a0', stepSize: 1 }}, grid: {{ color: 'rgba(255,255,255,0.05)' }} }}
    }},
    plugins: {{
      legend: {{ display: false }},
      zoom: {{
        pan: {{ enabled: true, mode: 'x' }},
        zoom: {{ wheel: {{ enabled: true }},
          drag: {{ enabled: true, backgroundColor: 'rgba(233,69,96,0.15)', borderColor: 'rgba(233,69,96,0.5)', borderWidth: 1 }},
          mode: 'x', onZoomComplete: onChartZoom }}
      }}
    }}
  }}
}});

function filterMarkers(fromDate, toDate) {{
  clusterGroup.clearLayers();
  let count = 0;
  markers.forEach(m => {{
    const iso = m.siteData.date_iso;
    if (!iso) {{ clusterGroup.addLayer(m); count++; return; }}
    if ((!fromDate || iso >= fromDate) && (!toDate || iso <= toDate)) {{ clusterGroup.addLayer(m); count++; }}
  }});
  document.getElementById('stats').textContent = `${{totalSites}} sites total | ${{count}} shown on map (${{deducedSites}} geocoded) | ${{datedSites}} with dates`;
}}

function onChartZoom({{ chart }}) {{
  const xScale = chart.scales.x;
  const minDate = new Date(xScale.min).toISOString().substring(0, 10);
  const maxDate = new Date(xScale.max).toISOString().substring(0, 10);
  document.getElementById('date-from').value = minDate;
  document.getElementById('date-to').value = maxDate;
  filterMarkers(minDate, maxDate);
}}

document.getElementById('apply-btn').addEventListener('click', () => {{
  const from = document.getElementById('date-from').value;
  const to = document.getElementById('date-to').value;
  filterMarkers(from || null, to || null);
}});
document.getElementById('reset-btn').addEventListener('click', () => {{
  document.getElementById('date-from').value = '';
  document.getElementById('date-to').value = '';
  timeChart.resetZoom();
  filterMarkers(null, null);
}});
if (agg.labels.length > 0) {{
  const allDates = SITES.filter(s => s.date_iso).map(s => s.date_iso).sort();
  document.getElementById('date-from').value = allDates[0];
  document.getElementById('date-to').value = allDates[allDates.length - 1];
}}
</script>
</body>
</html>"""


def build_detail_html(site):
    sid = esc(site["site_id"])
    lat = site["lat"]
    lon = site["lon"]
    lat_orig = site.get("lat_original")
    lon_orig = site.get("lon_original")
    has_coords = site["has_coords"]
    locality = esc(site["locality"])
    county = esc(site["county"])
    state = esc(site["state"])
    country = esc(site["country"])
    date_raw = esc(site["date_raw"])
    geocode_source = esc(site.get("geocode_source", ""))
    geocode_confidence = esc(site.get("geocode_confidence", ""))
    lat_str = f"{lat:.4f}" if lat is not None else ""
    lon_str = f"{lon:.4f}" if lon is not None else ""
    lat_orig_str = f"{lat_orig:.4f}" if lat_orig is not None else ""
    lon_orig_str = f"{lon_orig:.4f}" if lon_orig is not None else ""

    map_div = ""
    map_script = ""
    if has_coords:
        map_div = '<div id="detail-map" style="height:300px; width:100%; border-radius:8px; overflow:hidden;"></div>'
        map_script = f"""
        const dmap = L.map('detail-map').setView([{lat}, {lon}], 13);
        L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
          maxZoom: 19, attribution: '&copy; OpenStreetMap'
        }}).addTo(dmap);
        L.marker([{lat}, {lon}]).addTo(dmap);"""
    else:
        map_div = '<div style="height:300px;display:flex;align-items:center;justify-content:center;background:#0f3460;border-radius:8px;color:#888;">No coordinates available</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{sid} - Site Detail</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #1a1a2e; color: #e0e0e0; min-height: 100vh; }}

.top-bar {{ background: #16213e; padding: 12px 24px; display: flex; align-items: center; gap: 16px; border-bottom: 2px solid #0f3460; }}
.top-bar a {{ color: #e94560; text-decoration: none; font-size: 14px; display: flex; align-items: center; gap: 6px; }}
.top-bar a:hover {{ text-decoration: underline; }}
.top-bar h1 {{ font-size: 20px; color: #e94560; }}
.top-bar .site-badge {{ background: #0f3460; padding: 4px 12px; border-radius: 12px; font-size: 12px; color: #a0a0a0; }}

.content {{ max-width: 1100px; margin: 24px auto; padding: 0 24px; }}
.card-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-bottom: 24px; }}
@media (max-width: 768px) {{ .card-grid {{ grid-template-columns: 1fr; }} }}

.card {{ background: #16213e; border-radius: 12px; padding: 24px; border: 1px solid #0f3460; }}
.card h2 {{ font-size: 15px; color: #e94560; margin-bottom: 16px; text-transform: uppercase; letter-spacing: 1px; }}

.field-row {{ display: flex; padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,0.05); }}
.field-row:last-child {{ border-bottom: none; }}
.field-label {{ width: 120px; flex-shrink: 0; font-size: 12px; color: #888; text-transform: uppercase; letter-spacing: 0.5px; padding-top: 2px; }}
.field-value {{ font-size: 14px; line-height: 1.5; word-break: break-word; }}

.form-card {{ background: #16213e; border-radius: 12px; padding: 24px; border: 1px solid #533483; }}
.form-card h2 {{ font-size: 15px; color: #533483; margin-bottom: 16px; text-transform: uppercase; letter-spacing: 1px; }}
.form-row {{ display: flex; align-items: start; margin-bottom: 12px; gap: 12px; }}
.form-row label {{ width: 100px; flex-shrink: 0; font-size: 12px; color: #888; text-transform: uppercase; padding-top: 8px; }}
.form-row input, .form-row textarea {{ flex: 1; background: #0f3460; border: 1px solid #533483; color: #e0e0e0; padding: 8px 12px; border-radius: 6px; font-size: 14px; font-family: inherit; }}
.form-row textarea {{ min-height: 60px; resize: vertical; }}
.form-row input:focus, .form-row textarea:focus {{ outline: none; border-color: #e94560; }}

.submit-row {{ display: flex; align-items: center; gap: 16px; margin-top: 16px; }}
.btn-submit {{ background: #e94560; border: none; color: white; padding: 10px 24px; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 600; }}
.btn-submit:hover {{ background: #c73650; }}
.btn-submit:disabled {{ background: #555; cursor: not-allowed; }}
.toast {{ display: none; padding: 8px 16px; border-radius: 6px; font-size: 13px; }}
.toast.success {{ display: inline-block; background: rgba(46, 213, 115, 0.2); color: #2ed573; border: 1px solid #2ed573; }}
.toast.error {{ display: inline-block; background: rgba(233, 69, 96, 0.2); color: #e94560; border: 1px solid #e94560; }}
</style>
</head>
<body>

<div class="top-bar">
  <a href="/">&#8592; Back to Dashboard</a>
  <h1>{sid}</h1>
  <span class="site-badge">Site Detail Card</span>
</div>

<div class="content">
  <div class="card-grid">
    <!-- Left: Data fields -->
    <div class="card">
      <h2>Consensus Data</h2>
      <div class="field-row"><div class="field-label">Site ID</div><div class="field-value">{sid}</div></div>
      <div class="field-row"><div class="field-label">Latitude</div><div class="field-value">{lat_str}</div></div>
      <div class="field-row"><div class="field-label">Longitude</div><div class="field-value">{lon_str}</div></div>
      <div class="field-row"><div class="field-label">Orig. Lat</div><div class="field-value">{lat_orig_str}</div></div>
      <div class="field-row"><div class="field-label">Orig. Lon</div><div class="field-value">{lon_orig_str}</div></div>
      <div class="field-row"><div class="field-label">Geocode Src</div><div class="field-value">{geocode_source}</div></div>
      <div class="field-row"><div class="field-label">Confidence</div><div class="field-value">{geocode_confidence}</div></div>
      <div class="field-row"><div class="field-label">Locality</div><div class="field-value">{locality}</div></div>
      <div class="field-row"><div class="field-label">County</div><div class="field-value">{county}</div></div>
      <div class="field-row"><div class="field-label">State</div><div class="field-value">{state}</div></div>
      <div class="field-row"><div class="field-label">Country</div><div class="field-value">{country}</div></div>
      <div class="field-row"><div class="field-label">Date</div><div class="field-value">{date_raw}</div></div>
      <div class="field-row"><div class="field-label">Original</div><div class="field-value"><a href="#" class="notes-link" style="color:#e94560;text-decoration:none;" title="Link to original handwriting notes">View Original Notes &rarr;</a></div></div>
    </div>

    <!-- Right: Local map -->
    <div class="card">
      <h2>Location</h2>
      {map_div}
    </div>
  </div>

  <!-- Bottom: Refinement form -->
  <div class="form-card">
    <h2>Refine Record</h2>
    <form id="refine-form" onsubmit="return submitRefinement(event)">
      <div class="form-row"><label>Locality</label><textarea name="locality">{locality}</textarea></div>
      <div class="form-row"><label>Latitude</label><input type="text" name="latitude" value="{lat_str}"></div>
      <div class="form-row"><label>Longitude</label><input type="text" name="longitude" value="{lon_str}"></div>
      <div class="form-row"><label>County</label><input type="text" name="county" value="{county}"></div>
      <div class="form-row"><label>State</label><input type="text" name="state" value="{state}"></div>
      <div class="form-row"><label>Country</label><input type="text" name="country" value="{country}"></div>
      <div class="form-row"><label>Date</label><input type="text" name="date" value="{date_raw}"></div>
      <div class="submit-row">
        <button type="submit" class="btn-submit" id="submit-btn">Submit Refinement</button>
        <span class="toast" id="toast"></span>
      </div>
    </form>
  </div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
{map_script}
function submitRefinement(e) {{
  e.preventDefault();
  const form = document.getElementById('refine-form');
  const btn = document.getElementById('submit-btn');
  const toast = document.getElementById('toast');
  const data = Object.fromEntries(new FormData(form));
  btn.disabled = true;
  btn.textContent = 'Submitting...';
  toast.className = 'toast';
  toast.style.display = 'none';

  fetch('/site/{sid}/refine', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify(data)
  }})
  .then(r => r.json())
  .then(result => {{
    toast.className = 'toast success';
    toast.textContent = result.message || 'Saved successfully!';
    btn.disabled = false;
    btn.textContent = 'Submit Refinement';
  }})
  .catch(err => {{
    toast.className = 'toast error';
    toast.textContent = 'Error: ' + err.message;
    btn.disabled = false;
    btn.textContent = 'Submit Refinement';
  }});
  return false;
}}
</script>
</body>
</html>"""


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "" or path == "/":
            html = build_dashboard_html()
            self.respond(200, html, "text/html")
        elif path.startswith("/site/"):
            site_id = path[6:]  # after "/site/"
            site_id = site_id.replace("%20", " ").replace("+", " ")
            if site_id in SITES_BY_ID:
                html = build_detail_html(SITES_BY_ID[site_id])
                self.respond(200, html, "text/html")
            else:
                self.respond(404, f"<h1>Site '{esc(site_id)}' not found</h1>", "text/html")
        else:
            self.respond(404, "<h1>Not found</h1>", "text/html")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path.startswith("/site/") and path.endswith("/refine"):
            site_id = path[6:-7]  # between "/site/" and "/refine"
            site_id = site_id.replace("%20", " ").replace("+", " ")
            if site_id not in SITES_BY_ID:
                self.respond(404, json.dumps({"error": "Site not found"}), "application/json")
                return

            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8")
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                self.respond(400, json.dumps({"error": "Invalid JSON"}), "application/json")
                return

            # Save refinement
            refinement = {
                "site_id": site_id,
                "timestamp": datetime.now().isoformat(),
                **data,
            }
            save_refinement(refinement)
            self.respond(200, json.dumps({"message": f"Refinement saved for {site_id}"}), "application/json")
        else:
            self.respond(404, json.dumps({"error": "Not found"}), "application/json")

    def respond(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        encoded = body.encode("utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        # Quieter logging
        pass


def save_refinement(refinement):
    """Append a refinement record to refinements.json."""
    records = []
    if REFINEMENTS_FILE.exists():
        try:
            records = json.loads(REFINEMENTS_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            records = []
    records.append(refinement)
    REFINEMENTS_FILE.write_text(json.dumps(records, indent=2))


def main():
    load_sites()
    print(f"Loaded {len(SITES)} sites ({sum(1 for s in SITES if s['has_coords'])} with coordinates)")

    server = HTTPServer(("localhost", PORT), DashboardHandler)
    print(f"Server running at http://localhost:{PORT}")
    print("Press Ctrl+C to stop")

    # Open browser after short delay
    threading.Timer(0.5, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()


if __name__ == "__main__":
    main()
