#!/usr/bin/env python3
"""Check row ordering between merged output and original source TSV.

Compares row-by-row sequentially (not key-based) to find positional
mismatches — rows that exist in both files but appear at different positions.
"""

import csv, sys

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
    current_vid = ""
    result = []
    for r in rows:
        vid = r[COL_VERSEID].strip() if len(r) > COL_VERSEID else ""
        if vid:
            current_vid = vid
        result.append((r, current_vid))
    return result


def row_summary(row, vid):
    sh = row[COL_STRHEB].strip() if len(row) > COL_STRHEB else ""
    sg = row[COL_STRGRK].strip() if len(row) > COL_STRGRK else ""
    bsb = row[COL_BSB].strip() if len(row) > COL_BSB else ""
    return f"vid={vid!r} strH={sh!r} strG={sg!r} BSB={bsb!r}"


def is_padding(row):
    bsb = row[COL_BSB].strip() if len(row) > COL_BSB else ""
    sh = row[COL_STRHEB].strip() if len(row) > COL_STRHEB else ""
    sg = row[COL_STRGRK].strip() if len(row) > COL_STRGRK else ""
    return not bsb and not sh and not sg


def main():
    skip_padding = "--skip-padding" in sys.argv

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with open(args[0], encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        next(reader)
        merged = list(reader)
    with open(args[1], encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        next(reader)
        source = list(reader)

    print(f"Merged: {len(merged)} rows, Source: {len(source)} rows")
    if skip_padding:
        print("(skipping padding rows)")

    merged_vids = propagate_vid(merged)
    source_vids = propagate_vid(source)

    # Walk both files in parallel using two pointers
    mi, si = 0, 0
    in_order = 0
    displaced = 0
    only_source = 0
    only_merged = 0
    displaced_examples = []

    # Build source lookup for displaced detection: (vid, strH, strG, bsb) -> list of source indices
    from collections import defaultdict
    src_positions = defaultdict(list)
    for i, (r, vid) in enumerate(source_vids):
        if skip_padding and is_padding(r):
            continue
        sh = r[COL_STRHEB].strip() if len(r) > COL_STRHEB else ""
        sg = r[COL_STRGRK].strip() if len(r) > COL_STRGRK else ""
        bsb = r[COL_BSB].strip() if len(r) > COL_BSB else ""
        src_positions[(vid, sh, sg, bsb)].append(i)

    mrg_positions = defaultdict(list)
    for i, (r, vid) in enumerate(merged_vids):
        if skip_padding and is_padding(r):
            continue
        sh = r[COL_STRHEB].strip() if len(r) > COL_STRHEB else ""
        sg = r[COL_STRGRK].strip() if len(r) > COL_STRGRK else ""
        bsb = r[COL_BSB].strip() if len(r) > COL_BSB else ""
        mrg_positions[(vid, sh, sg, bsb)].append(i)

    # Sequential comparison: walk both files row by row
    # Use simple sequential diff (like diff/LCS but cheaper)
    # For each row in source, find if it matches the current merged row
    consume_src = defaultdict(int)  # key -> next source index to use
    consume_mrg = defaultdict(int)  # key -> next merged index to use

    # Map each source row to its matched merged row index (if any)
    src_to_mrg = {}
    for key in src_positions:
        s_indices = src_positions[key]
        m_indices = mrg_positions.get(key, [])
        for j, s_idx in enumerate(s_indices):
            if j < len(m_indices):
                src_to_mrg[s_idx] = m_indices[j]

    # Check ordering: source rows matched to merged rows should have increasing merged indices
    last_mrg_idx = -1
    out_of_order = []
    matched_count = 0
    unmatched_source = 0

    for s_idx in range(len(source_vids)):
        if s_idx not in src_to_mrg:
            unmatched_source += 1
            continue
        m_idx = src_to_mrg[s_idx]
        matched_count += 1
        if m_idx < last_mrg_idx:
            _, vid = source_vids[s_idx]
            row = source_vids[s_idx][0]
            out_of_order.append((s_idx, m_idx, last_mrg_idx, vid, row))
        else:
            last_mrg_idx = m_idx

    print(f"Matched (by key): {matched_count}")
    print(f"Unmatched source rows: {unmatched_source}")
    print(f"Out-of-order rows: {len(out_of_order)}")

    if out_of_order:
        # Group by verse
        from collections import Counter
        vid_counts = Counter()
        for s_idx, m_idx, prev_m, vid, row in out_of_order:
            vid_counts[vid] += 1

        print(f"\nOut-of-order rows by verse ({len(vid_counts)} verses affected):")
        for vid, cnt in vid_counts.most_common(20):
            print(f"  {vid}: {cnt} rows")

        print(f"\nFirst 20 out-of-order examples:")
        for s_idx, m_idx, prev_m, vid, row in out_of_order[:20]:
            bsb = row[COL_BSB].strip() if len(row) > COL_BSB else ""
            sh = row[COL_STRHEB].strip() if len(row) > COL_STRHEB else ""
            print(f"  source[{s_idx+2}] -> merged[{m_idx+2}] "
                  f"(prev merged was [{prev_m+2}])  "
                  f"vid={vid!r} strH={sh!r} BSB={bsb!r}")
    else:
        print("\nAll matched rows are in correct order!")


if __name__ == "__main__":
    main()
