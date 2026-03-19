#!/usr/bin/env python3
"""
Deduce and validate coordinates for site consensus data.

For sites without coordinates: geocode from locality/county/state.
For sites with coordinates: validate against state/county, re-geocode if mismatch.

Uses Nominatim (OpenStreetMap) API — free, no key, 1 req/sec rate limit.
Outputs sites_deduce.tsv with deduced coordinates and confidence levels.

Usage: python3 geocode.py
"""

import csv
import json
import time
import urllib.request
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).parent
INPUT = BASE_DIR / "sites_consensus.tsv"
OUTPUT = BASE_DIR / "sites_deduce.tsv"
CACHE_FILE = BASE_DIR / "geocode_cache.json"

NOMINATIM_URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "FishnoteGeocoder/1.0"
RATE_LIMIT = 1.1  # seconds between requests

# State name normalization map
STATE_NORMALIZE = {
    # Standard 2-letter
    "AL": "AL", "AK": "AK", "AZ": "AZ", "AR": "AR", "CA": "CA",
    "CO": "CO", "CT": "CT", "DE": "DE", "FL": "FL", "GA": "GA",
    "HI": "HI", "ID": "ID", "IL": "IL", "IN": "IN", "IA": "IA",
    "KS": "KS", "KY": "KY", "LA": "LA", "ME": "ME", "MD": "MD",
    "MA": "MA", "MI": "MI", "MN": "MN", "MS": "MS", "MO": "MO",
    "MT": "MT", "NE": "NE", "NV": "NV", "NH": "NH", "NJ": "NJ",
    "NM": "NM", "NY": "NY", "NC": "NC", "ND": "ND", "OH": "OH",
    "OK": "OK", "OR": "OR", "PA": "PA", "RI": "RI", "SC": "SC",
    "SD": "SD", "TN": "TN", "TX": "TX", "UT": "UT", "VT": "VT",
    "VA": "VA", "WA": "WA", "WV": "WV", "WI": "WI", "WY": "WY",
    # Territories
    "PR": "PR", "AS": "AS", "GU": "GU", "VI": "VI", "DC": "DC",
    # Abbreviated with periods
    "N.C.": "NC", "N.C": "NC", "S.C.": "SC", "S.C": "SC",
    "N.Y.": "NY", "N.J.": "NJ", "N.M.": "NM", "N.H.": "NH",
    "N.D.": "ND", "S.D.": "SD", "W.V.": "WV", "R.I.": "RI",
    "VA.": "VA", "MD.": "MD",
    # Common abbreviations
    "ALA.": "AL", "ALA": "AL",
    "ARK": "AR", "ARK.": "AR", "AR.": "AR",
    "CAL.": "CA", "CALIF.": "CA", "CALIF": "CA",
    "COLO.": "CO", "CONN.": "CT",
    "DEL.": "DE",
    "FLA.": "FL", "FLA": "FL",
    "ILL.": "IL", "IND.": "IN",
    "KANS.": "KS", "KAN.": "KS",
    "KY.": "KY",
    "LA.": "LA",
    "MASS.": "MA",
    "MICH.": "MI", "MI": "MI",
    "MINN.": "MN", "MINN": "MN",
    "MISS.": "MS", "MS": "MS",
    "MO.": "MO",
    "MONT.": "MT",
    "NEBR.": "NE", "NEB.": "NE",
    "NEV.": "NV",
    "OKLA.": "OK",
    "ORE.": "OR", "OREG.": "OR", "ORE": "OR",
    "PA.": "PA", "PENN.": "PA",
    "TENN.": "TN", "TN.": "TN",
    "TEX.": "TX",
    "VT.": "VT",
    "WA.": "WA", "WASH.": "WA", "WASH": "WA",
    "WIS.": "WI", "WISC.": "WI",
    "WYO.": "WY",
    # Full names
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
    "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID",
    "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
    "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
    "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE",
    "NEVADA": "NV", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ",
    "NEW MEXICO": "NM", "NEW YORK": "NY", "NORTH CAROLINA": "NC",
    "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR",
    "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC",
    "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT",
    "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
    # Territories
    "AMERICAN SAMOA": "AS", "AM. SAMOA": "AS", "PUERTO RICO": "PR",
    "GUAM": "GU",
    # Special cases from our data
    "TUTUILA I.": "AS", "TUTUILA IS.": "AS", "TUTUILA ISLAND": "AS",
    "VA - MD": "VA",
    "BLOUNT": "",  # county name in state field — skip
}

# State abbreviation to full name for geocoding queries
STATE_FULL = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "AS": "American Samoa", "PR": "Puerto Rico", "GU": "Guam",
    "DC": "District of Columbia",
}

# Geocode cache to avoid duplicate requests
_cache = {}
_last_request_time = 0


def load_cache():
    global _cache
    if CACHE_FILE.exists():
        try:
            _cache = json.loads(CACHE_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            _cache = {}


def save_cache():
    CACHE_FILE.write_text(json.dumps(_cache, indent=2))


def normalize_state(raw):
    """Normalize state string to 2-letter abbreviation."""
    if not raw:
        return ""
    cleaned = raw.strip().rstrip(".")
    # Try exact match (case-insensitive)
    upper = cleaned.upper()
    # Try with period
    for variant in [upper, upper + ".", cleaned, cleaned + "."]:
        if variant in STATE_NORMALIZE:
            return STATE_NORMALIZE[variant]
        if variant.upper() in STATE_NORMALIZE:
            return STATE_NORMALIZE[variant.upper()]
    # Try without trailing numbers/junk
    import re
    cleaned2 = re.sub(r"\s+\d.*$", "", cleaned).strip()
    upper2 = cleaned2.upper()
    for variant in [upper2, upper2 + "."]:
        if variant in STATE_NORMALIZE:
            return STATE_NORMALIZE[variant]
    # Check if it contains a known state name
    for key, val in STATE_NORMALIZE.items():
        if key in upper and len(key) > 2:
            return val
    return ""


def nominatim_search(query, country="us"):
    """Search Nominatim for a location. Returns (lat, lon, display_name) or None."""
    global _last_request_time

    cache_key = f"search:{query}:{country}"
    if cache_key in _cache:
        r = _cache[cache_key]
        if r is None:
            return None
        return r["lat"], r["lon"], r.get("display", "")

    # Rate limit
    elapsed = time.time() - _last_request_time
    if elapsed < RATE_LIMIT:
        time.sleep(RATE_LIMIT - elapsed)

    params = urllib.parse.urlencode({
        "q": query,
        "format": "json",
        "limit": 1,
        "countrycodes": country,
    })
    url = f"{NOMINATIM_URL}/search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    try:
        _last_request_time = time.time()
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        if data:
            lat = float(data[0]["lat"])
            lon = float(data[0]["lon"])
            display = data[0].get("display_name", "")
            _cache[cache_key] = {"lat": lat, "lon": lon, "display": display}
            save_cache()
            return lat, lon, display
        else:
            _cache[cache_key] = None
            save_cache()
            return None
    except Exception as e:
        print(f"  Geocode error for '{query}': {e}")
        return None


def nominatim_reverse(lat, lon):
    """Reverse geocode lat/lon. Returns dict with state, county, etc."""
    global _last_request_time

    cache_key = f"reverse:{lat:.4f},{lon:.4f}"
    if cache_key in _cache:
        return _cache[cache_key]

    elapsed = time.time() - _last_request_time
    if elapsed < RATE_LIMIT:
        time.sleep(RATE_LIMIT - elapsed)

    params = urllib.parse.urlencode({
        "lat": lat,
        "lon": lon,
        "format": "json",
        "zoom": 10,
    })
    url = f"{NOMINATIM_URL}/reverse?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    try:
        _last_request_time = time.time()
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        addr = data.get("address", {})
        result = {
            "state": addr.get("state", ""),
            "county": addr.get("county", ""),
            "display": data.get("display_name", ""),
        }
        _cache[cache_key] = result
        save_cache()
        return result
    except Exception as e:
        print(f"  Reverse geocode error for {lat},{lon}: {e}")
        return None


def state_matches(state_abbr, reverse_state):
    """Check if reverse-geocoded state matches our normalized state."""
    if not state_abbr or not reverse_state:
        return False
    full = STATE_FULL.get(state_abbr, "").lower()
    rev_lower = reverse_state.lower()
    return full == rev_lower or state_abbr.lower() == rev_lower


def geocode_site(site):
    """Attempt to geocode a site. Returns (lat, lon, source, confidence)."""
    state_abbr = normalize_state(site["state"])
    state_full = STATE_FULL.get(state_abbr, site["state"])
    county = site["county"].strip()
    locality = site["locality"].strip()
    country = site.get("country", "").strip() or "USA"

    # Determine country code for Nominatim
    cc = "us"
    if state_abbr == "AS":
        cc = "as"
    elif state_abbr == "PR":
        cc = "pr"
    elif "panama" in country.lower() or "panama" in locality.lower():
        cc = "pa"
    elif "thailand" in (site.get("state", "") + country).lower():
        cc = ""  # no country filter

    # Try locality + county + state
    if locality and county and state_full:
        query = f"{locality}, {county} County, {state_full}"
        result = nominatim_search(query, cc)
        if result:
            lat, lon, display = result
            if state_matches(state_abbr, _get_state_from_display(display, state_full)):
                return lat, lon, "locality", "high"

    # Try county + state
    if county and state_full:
        query = f"{county} County, {state_full}"
        result = nominatim_search(query, cc)
        if result:
            lat, lon, display = result
            return lat, lon, "county", "medium"

    # Try state only
    if state_full:
        query = state_full
        result = nominatim_search(query, cc)
        if result:
            lat, lon, display = result
            return lat, lon, "state", "low"

    return None, None, "failed", "none"


def _get_state_from_display(display_name, expected_state):
    """Extract state from Nominatim display_name for validation."""
    parts = [p.strip() for p in display_name.split(",")]
    for part in parts:
        if part.lower() == expected_state.lower():
            return part
    # Check if expected state appears anywhere
    if expected_state.lower() in display_name.lower():
        return expected_state
    return ""


def main():
    load_cache()

    with open(INPUT) as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows = list(reader)

    print(f"Processing {len(rows)} sites...")
    results = []

    for i, r in enumerate(rows):
        sid = r["site_id"]
        lat_s, lon_s = r.get("latitude", ""), r.get("longitude", "")
        has_coords = bool(lat_s and lon_s)
        state_abbr = normalize_state(r["state"])

        try:
            orig_lat = float(lat_s) if lat_s else None
            orig_lon = float(lon_s) if lon_s else None
        except ValueError:
            orig_lat = orig_lon = None
            has_coords = False

        print(f"[{i+1}/{len(rows)}] {sid}", end="")

        if has_coords and orig_lat is not None:
            # Validate existing coordinates
            rev = nominatim_reverse(orig_lat, orig_lon)
            if rev and state_abbr:
                if state_matches(state_abbr, rev.get("state", "")):
                    print(f" - validated (coords match {state_abbr})")
                    results.append({
                        **r,
                        "state_normalized": state_abbr,
                        "latitude_deduced": orig_lat,
                        "longitude_deduced": orig_lon,
                        "geocode_source": "original_validated",
                        "geocode_confidence": "high",
                    })
                    continue
                else:
                    print(f" - MISMATCH (coords in {rev.get('state','?')}, expected {state_abbr}), re-geocoding...")
            else:
                # No state to validate against — accept original
                if not state_abbr:
                    print(f" - no state to validate, keeping original")
                    results.append({
                        **r,
                        "state_normalized": state_abbr,
                        "latitude_deduced": orig_lat,
                        "longitude_deduced": orig_lon,
                        "geocode_source": "original_unvalidated",
                        "geocode_confidence": "medium",
                    })
                    continue
                else:
                    print(f" - reverse geocode failed, re-geocoding...")
        else:
            print(f" - no coords, geocoding...", end="")

        # Geocode from text fields
        lat, lon, source, confidence = geocode_site(r)
        if lat is not None:
            print(f" -> {source} ({confidence}): {lat:.4f}, {lon:.4f}")
        else:
            print(f" -> FAILED")

        results.append({
            **r,
            "state_normalized": state_abbr,
            "latitude_deduced": lat if lat is not None else "",
            "longitude_deduced": lon if lon is not None else "",
            "geocode_source": source,
            "geocode_confidence": confidence,
        })

    # Write output
    out_fields = [
        "site_id", "latitude", "longitude",
        "latitude_deduced", "longitude_deduced",
        "geocode_source", "geocode_confidence",
        "locality", "county", "state", "state_normalized", "country", "date",
    ]
    with open(OUTPUT, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=out_fields, delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    # Summary
    sources = {}
    for r in results:
        s = r["geocode_source"]
        sources[s] = sources.get(s, 0) + 1
    print(f"\nWrote {len(results)} rows to {OUTPUT}")
    print("Summary:")
    for source, count in sorted(sources.items(), key=lambda x: -x[1]):
        print(f"  {source}: {count}")


if __name__ == "__main__":
    main()
