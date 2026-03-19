#!/usr/bin/env python3
"""
Consensus call script for sites.json.

Groups records by site_id (5 models, excluding DeepSeek-V3.2) and produces a
single consensus row per site. For locality, uses word-level sequence alignment
+ majority vote. For other text fields, uses string-level majority vote. For
coordinates, uses mode (rounded to 4dp) with median fallback.

Outputs sites_consensus.tsv.
"""

import json
import csv
import re
import statistics
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

INPUT = Path(__file__).parent / "sites.json"
OUTPUT = Path(__file__).parent / "sites_consensus.tsv"

EXCLUDE_MODELS = {"DeepSeek-V3.2"}
FIELDS = ["latitude", "longitude", "locality", "county", "state", "country", "date"]
COORD_FIELDS = {"latitude", "longitude"}


def normalize(value):
    """Normalize a value for comparison: strip whitespace, collapse newlines."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    s = str(value).strip()
    if not s:
        return None
    return s


def tokenize(s):
    """Split a locality string into words."""
    if not s:
        return []
    return re.split(r"\s+", s.replace("\n", " ").strip())


def consensus_locality(values):
    """Word-level alignment + majority vote for locality strings.

    1. Tokenize each model's locality into words.
    2. Pick the median-length sequence as alignment reference.
    3. Align each sequence to reference via SequenceMatcher.
    4. At each aligned position, majority-vote the word.
    5. Include position if >= 2 models contribute a word there.
    6. Join winning words with spaces.
    """
    seqs = [tokenize(normalize(v)) for v in values]
    seqs = [s for s in seqs if s]  # drop empty
    if not seqs:
        return ""
    if len(seqs) == 1:
        return " ".join(seqs[0])

    # Pick median-length sequence as reference
    seqs_by_len = sorted(seqs, key=len)
    ref = seqs_by_len[len(seqs_by_len) // 2]

    # Align each sequence to reference
    aligned = []
    for seq in seqs:
        sm = SequenceMatcher(None, ref, seq)
        row = [None] * len(ref)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    row[i1 + k] = seq[j1 + k]
            elif tag == "replace":
                for k in range(min(i2 - i1, j2 - j1)):
                    row[i1 + k] = seq[j1 + k]
        aligned.append(row)

    # Vote at each position
    consensus_words = []
    for i in range(len(ref)):
        col = [a[i] for a in aligned if a[i] is not None]
        if len(col) < 2:
            continue
        counter = Counter(col)
        winner = counter.most_common(1)[0][0]
        consensus_words.append(winner)

    return " ".join(consensus_words) if consensus_words else " ".join(ref)


def consensus_text(values):
    """Majority vote for text fields (case-preserved, stripped)."""
    cleaned = [normalize(v) for v in values]
    lookup = {}
    for c in cleaned:
        if c is not None:
            key = c.lower().replace("\n", " ")
            if key not in lookup:
                lookup[key] = c
    keys = [c.lower().replace("\n", " ") for c in cleaned if c is not None]
    if not keys:
        return ""
    counter = Counter(keys)
    winner_key = counter.most_common(1)[0][0]
    return lookup[winner_key].replace("\n", " ")


def consensus_coord(values):
    """Majority vote for coordinates (rounded to 4dp), median fallback."""
    nums = []
    for v in values:
        if v is not None:
            try:
                nums.append(float(v))
            except (ValueError, TypeError):
                continue
    if not nums:
        return ""
    rounded = [round(n, 4) for n in nums]
    counter = Counter(rounded)
    top_count = counter.most_common(1)[0][1]
    if top_count > 1:
        return counter.most_common(1)[0][0]
    return round(statistics.median(nums), 4)


def main():
    with open(INPUT) as f:
        data = json.load(f)

    # Group by site_id, excluding DeepSeek
    groups = defaultdict(list)
    for record in data:
        if record["model"] not in EXCLUDE_MODELS:
            groups[record["site_id"]].append(record)

    site_ids = sorted(groups.keys())

    with open(OUTPUT, "w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["site_id"] + FIELDS)

        for site_id in site_ids:
            records = groups[site_id]
            row = [site_id]
            for field in FIELDS:
                values = [r.get(field) for r in records]
                if field in COORD_FIELDS:
                    row.append(consensus_coord(values))
                elif field == "locality":
                    row.append(consensus_locality(values))
                else:
                    row.append(consensus_text(values))
            writer.writerow(row)

    print(f"Wrote {len(site_ids)} consensus rows to {OUTPUT}")


if __name__ == "__main__":
    main()
