#!/usr/bin/env python3
"""Fast diff between merged output and original source TSV.
Uses consume-pointer matching: for each key, track next-to-use index.
This avoids the expensive set-membership check that made previous versions slow."""

import csv, sys
from collections import defaultdict, Counter

COL_NAMES = {
    0: "Heb Sort", 1: "Greek Sort", 2: "BSB Sort", 3: "Verse",
    4: "Language", 5: "WLC1", 6: "WLC2", 7: "Translit",
    8: "Parsing1", 9: "Parsing2", 10: "Str Heb", 11: "Str Grk",
    12: "VerseId", 13: "Hdg", 14: "Crossref", 15: "Par",
    16: "Space", 17: "begQ", 18: "BSB version", 19: "pnc",
    20: "endQ", 21: "footnotes", 22: "EndText"
}

COL_VERSEID = 12
COL_STRHEB = 10
COL_STRGRK = 11
COL_BSB = 18

def propagate_vid(rows):
    """Propagate VerseId to subsequent rows (same as merge_tsv.py)."""
    current_vid = ""
    result = []
    for r in rows:
        vid = r[COL_VERSEID].strip() if len(r) > COL_VERSEID else ""
        if vid:
            current_vid = vid
        result.append((r, current_vid))
    return result

def make_key(row, vid):
    sh = row[COL_STRHEB] if len(row) > COL_STRHEB else ""
    sg = row[COL_STRGRK] if len(row) > COL_STRGRK else ""
    bsb = row[COL_BSB].strip() if len(row) > COL_BSB else ""
    return (vid, sh, sg, bsb)

def main():
    # Read files
    with open(sys.argv[1], encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        next(reader)
        merged = list(reader)
    with open(sys.argv[2], encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        next(reader)
        source = list(reader)

    print(f"Merged: {len(merged)} rows, Source: {len(source)} rows")

    # Propagate verse IDs (same logic as merge_tsv.py)
    merged_with_vid = propagate_vid(merged)
    source_with_vid = propagate_vid(source)

    # Build source lookup: key -> list of (index, row)
    src_idx = defaultdict(list)
    for i, (r, vid) in enumerate(source_with_vid):
        src_idx[make_key(r, vid)].append((i, r))

    # Consume pointers: key -> next position in list to use
    consume = defaultdict(int)

    col_diffs = Counter()
    col_patterns = defaultdict(Counter)
    matched = 0
    unmatched_m = 0
    src_used_count = 0

    for mr, mvid in merged_with_vid:
        key = make_key(mr, mvid)
        candidates = src_idx.get(key)
        if not candidates:
            unmatched_m += 1
            continue

        pos = consume[key]
        if pos >= len(candidates):
            unmatched_m += 1
            continue

        consume[key] = pos + 1
        matched += 1
        src_used_count += 1
        _, sr = candidates[pos]
        ncols = min(len(mr), len(sr))
        for col in range(ncols):
            if mr[col] != sr[col]:
                col_diffs[col] += 1
                if sum(col_patterns[col].values()) < 15:
                    col_patterns[col][(mr[col], sr[col])] += 1

    unmatched_s = len(source) - src_used_count

    print(f"Matched: {matched}")
    print(f"Unmatched merged: {unmatched_m}")
    print(f"Unmatched source: {unmatched_s}")

    if col_diffs:
        print(f"\n{'Column':<20} {'Diffs':>8}")
        print("-" * 30)
        for col in sorted(col_diffs):
            print(f"{COL_NAMES.get(col, f'col{col}'):<20} {col_diffs[col]:>8}")

        for col in sorted(col_diffs):
            name = COL_NAMES.get(col, f"col{col}")
            print(f"\n{name} ({col_diffs[col]} diffs):")
            for (mv, sv), cnt in col_patterns[col].most_common(10):
                print(f"  {cnt:5d}x  merged={mv!r} vs source={sv!r}")
    else:
        print("\nNo column differences found in matched rows!")

    if unmatched_s > 0:
        print(f"\nUnmatched source rows ({unmatched_s}):")
        # Find unmatched by checking which keys had leftover entries
        bsb_vals = Counter()
        for key, candidates in src_idx.items():
            used = consume.get(key, 0)
            for _, r in candidates[used:]:
                bsb = r[COL_BSB].strip() if len(r) > COL_BSB else ""
                bsb_vals[bsb] += 1
        for v, c in bsb_vals.most_common(10):
            print(f"  {c:4d}x BSB={v!r}")

if __name__ == "__main__":
    main()
