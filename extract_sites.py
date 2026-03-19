#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["click"]
# ///
"""Extract geographic site information from FishNotes JSON transcriptions."""

import json
import re
import sys
from pathlib import Path

import click


def parse_coordinate(raw: str) -> float | None:
    """Parse a coordinate string into a decimal float.

    Handles: '35.5873° N', '35.5873 N', '-84.0646', '84.0646° W',
             '84.0646 W', plain decimals.
    """
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip().replace("°", "")
    # Check for direction suffix
    match = re.match(r"^([+-]?\d+\.?\d*)\s*([NSEW]?)$", raw, re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1))
    direction = match.group(2).upper()
    if direction in ("S", "W"):
        value = -abs(value)
    elif direction in ("N", "E"):
        value = abs(value)
    return value


def parse_lat_long_combined(raw: str) -> tuple[float | None, float | None]:
    """Parse combined lat/long fields like '35.65833 / -78.81500' or
    '30.43500, -85.87000 / 30.37500, -85.90500' (takes first point).
    """
    if not raw or not isinstance(raw, str):
        return None, None

    # If there are multiple coordinate pairs separated by ' / ', take first pair
    # First, try to split on ' / ' and see if first chunk has two numbers
    parts = raw.split("/")
    first_part = parts[0].strip()

    # Try comma-separated pair: "30.43500, -85.87000"
    comma_parts = [p.strip() for p in first_part.split(",")]
    if len(comma_parts) == 2:
        lat = parse_coordinate(comma_parts[0])
        lon = parse_coordinate(comma_parts[1])
        if lat is not None and lon is not None:
            return lat, lon

    # Try space-separated pair: "35.65833  -78.81500"
    space_parts = first_part.split()
    if len(space_parts) >= 2:
        # Could be "35.5873° N   84.0646° W" already handled separately
        # Or "35.65833 -78.81500"
        lat = parse_coordinate(space_parts[0])
        # Try last token as lon
        lon = parse_coordinate(space_parts[-1])
        if lat is not None and lon is not None:
            return lat, lon

    # Try the two halves around ' / '
    if len(parts) == 2:
        lat = parse_coordinate(parts[0].strip())
        lon = parse_coordinate(parts[1].strip())
        if lat is not None and lon is not None:
            return lat, lon

    return None, None


# Keys to skip entirely — these are never geographic fields
SKIP_KEYS = {
    "transcription notes", "transcription_notes", "species collected",
    "species list", "form_type", "form_types", "handwritten_notes",
    "add. notes/species lists etc.", "add. notes/species lists etc. on back",
    "comments", "notes", "notes add", "bottom notes", "misc",
    "legibility_issues", "uncertainties", "general",
}

# State-like keys that should NOT be matched
NOT_STATE_KEYS = {
    "sta#", "substrate", "species", "stream", "salinity", "shore",
    "shore type", "shore.", "station", "start", "status",
}


def is_in_transcription_notes(key_path: list[str]) -> bool:
    """Check if the current key path is inside a transcription notes block."""
    for k in key_path:
        kl = k.lower().strip()
        if "transcription" in kl and "note" in kl:
            return True
    return False


def extract_geo_fields(data, key_path: list[str] | None = None) -> dict:
    """Recursively extract geographic fields from a JSON object.

    Returns dict with keys: lat, lon, locality, county, state, country,
    drainage, date, collectors. Each value is a string or None.
    First non-empty value found wins for each field.
    """
    if key_path is None:
        key_path = []

    result = {
        "lat": None, "lon": None, "lat_long_combined": None,
        "locality": None, "county": None, "state": None,
        "country": None, "drainage": None, "date": None,
        "collectors": None,
    }

    if isinstance(data, dict):
        for key, value in data.items():
            kl = key.lower().strip()

            # Skip transcription notes and other non-geographic sections
            if kl in SKIP_KEYS:
                continue

            current_path = key_path + [key]

            # Skip if we're inside transcription notes
            if is_in_transcription_notes(current_path):
                continue

            # Check if this key matches a geographic field
            if isinstance(value, str) and value.strip():
                val = value.strip()

                # Latitude/Longitude combined
                if kl in ("lat/long", "lat/long.", "lat./long.", "lat./long"):
                    if result["lat_long_combined"] is None:
                        result["lat_long_combined"] = val

                # Latitude
                elif kl in ("lat", "lat.", "latitude"):
                    if result["lat"] is None:
                        result["lat"] = val

                # Longitude
                elif kl in ("long", "long.", "longitude"):
                    if result["lon"] is None:
                        result["lon"] = val

                # Locality
                elif kl in ("locality",):
                    if result["locality"] is None:
                        result["locality"] = val

                # County
                elif kl in ("counties", "county", "co", "co."):
                    if result["county"] is None:
                        result["county"] = val

                # State
                elif kl in ("st/prov.", "st./prov.", "st/prov", "st./prov",
                             "st", "st.", "state"):
                    if kl not in NOT_STATE_KEYS:
                        if result["state"] is None:
                            result["state"] = val

                # Country
                elif kl in ("country",):
                    # Skip marine "country (if coastal collection)" if empty
                    if result["country"] is None:
                        result["country"] = val

                # Drainage
                elif any(term in kl for term in (
                    "drainage", "principal drainage", "basin",
                    "river-subbasins", "river subbasins", "subsystem",
                )):
                    if result["drainage"] is None:
                        result["drainage"] = val

                # Date
                elif kl == "date":
                    if result["date"] is None:
                        result["date"] = val

                # Collectors
                elif kl in ("collectors", "coll'rs", "collector(s)"):
                    if result["collectors"] is None:
                        result["collectors"] = val

            # Recurse into nested structures
            if isinstance(value, (dict, list)):
                child = extract_geo_fields(value, current_path)
                for field in result:
                    if result[field] is None and child[field] is not None:
                        result[field] = child[field]

    elif isinstance(data, list):
        for item in data:
            if isinstance(item, (dict, list)):
                child = extract_geo_fields(item, key_path)
                for field in result:
                    if result[field] is None and child[field] is not None:
                        result[field] = child[field]

    return result


def process_json_file(filepath: Path, site_id: str, input_path: Path) -> dict:
    """Process a single JSON file and return a geographic record."""
    model = filepath.stem
    warnings = []

    with open(filepath) as f:
        text = f.read().strip()
    # Some files are wrapped in markdown code fences
    if text.startswith("```"):
        # Strip opening ```json and closing ```
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)
    data = json.loads(text)
    relative_filename = str(filepath.relative_to(input_path))

    fields = extract_geo_fields(data)

    # Parse coordinates
    lat = None
    lon = None

    # Try separate lat/lon fields first
    if fields["lat"]:
        # Sometimes lat field contains both coords embedded in locality text
        # Try to parse just the coordinate part
        lat_raw = fields["lat"]
        # Strip trailing slash or extra chars
        lat_raw = re.sub(r"[/,\s]+$", "", lat_raw)
        lat = parse_coordinate(lat_raw)
        if lat is None:
            warnings.append(f"Could not parse latitude: {fields['lat']!r}")

    if fields["lon"]:
        lon_raw = fields["lon"]
        lon_raw = re.sub(r"[/,\s]+$", "", lon_raw)
        lon = parse_coordinate(lon_raw)
        if lon is None:
            warnings.append(f"Could not parse longitude: {fields['lon']!r}")

    # If we didn't get lat/lon from separate fields, try combined field
    if (lat is None or lon is None) and fields["lat_long_combined"]:
        clat, clon = parse_lat_long_combined(fields["lat_long_combined"])
        if lat is None and clat is not None:
            lat = clat
        if lon is None and clon is not None:
            lon = clon

    # Also check if locality field contains embedded coordinates
    if (lat is None or lon is None) and fields["locality"]:
        loc = fields["locality"]
        # Look for coordinate patterns in locality text
        coord_match = re.search(
            r"(\d+\.?\d*)\s*°?\s*([NS])\s+(\d+\.?\d*)\s*°?\s*([EW])",
            loc, re.IGNORECASE,
        )
        if coord_match:
            lat_val = float(coord_match.group(1))
            if coord_match.group(2).upper() == "S":
                lat_val = -lat_val
            lon_val = float(coord_match.group(3))
            if coord_match.group(4).upper() == "W":
                lon_val = -lon_val
            if lat is None:
                lat = lat_val
            if lon is None:
                lon = lon_val

    # Ensure longitude is negative for US locations if it's positive and > 50
    if lon is not None and lon > 50:
        lon = -lon

    # Warnings for missing data
    if lat is None or lon is None:
        warnings.append("WARNING: Could not determine coordinates")
    if not fields["locality"]:
        warnings.append("WARNING: No locality information found")

    # Clean locality — remove embedded coordinates if present
    locality = fields["locality"]
    if locality:
        # Remove coordinate lines from locality
        locality = re.sub(
            r"\n?\s*\d+\.?\d*\s*°?\s*[NS]\s+\d+\.?\d*\s*°?\s*[EW].*$",
            "", locality, flags=re.IGNORECASE,
        ).strip()
        # Remove trailing commas
        locality = locality.rstrip(",").strip()

    record = {
        "site_id": site_id,
        "model": model,
        "filename": relative_filename,
        "latitude": round(lat, 6) if lat is not None else None,
        "longitude": round(lon, 6) if lon is not None else None,
        "locality": locality or None,
        "county": fields["county"],
        "state": fields["state"],
        "country": fields["country"],
        "drainage": fields["drainage"],
        "date": fields["date"],
        "collectors": fields["collectors"],
        "verbatim": data,
    }

    if warnings:
        record["warnings"] = warnings

    return record


@click.command()
@click.argument("input_dir", type=click.Path(exists=True, file_okay=False))
@click.option("-o", "--output", "output_file", default=None,
              help="Output JSON file (default: stdout)")
def main(input_dir: str, output_file: str | None):
    """Extract geographic site information from FishNotes JSON transcriptions.

    INPUT_DIR should be the FishNotes_Results directory.
    """
    input_path = Path(input_dir)
    records = []
    warn_count = 0

    # Sort site directories for consistent output
    site_dirs = sorted(
        [d for d in input_path.iterdir() if d.is_dir() and d.name.startswith("WCS-")],
        key=lambda d: d.name,
    )

    for site_dir in site_dirs:
        site_id = site_dir.name
        json_files = sorted(site_dir.glob("*.json"))

        if not json_files:
            click.echo(f"WARNING: {site_id}: no JSON files found", err=True)
            warn_count += 1
            continue

        for jf in json_files:
            try:
                record = process_json_file(jf, site_id, input_path)
                records.append(record)
                if "warnings" in record:
                    for w in record["warnings"]:
                        if w.startswith("WARNING:"):
                            click.echo(f"{site_id}/{jf.name}: {w}", err=True)
                            warn_count += 1
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                click.echo(f"ERROR: {site_id}/{jf.name}: {e}", err=True)
                warn_count += 1

    output = json.dumps(records, indent=2, ensure_ascii=False)

    if output_file:
        Path(output_file).write_text(output + "\n")
        click.echo(
            f"Wrote {len(records)} records from {len(site_dirs)} sites to {output_file}",
            err=True,
        )
    else:
        click.echo(output)

    if warn_count:
        click.echo(f"{warn_count} warnings/errors (see above)", err=True)


if __name__ == "__main__":
    main()
