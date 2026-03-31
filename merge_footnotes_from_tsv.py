#!/usr/bin/python3
"""Replace footnotes in a USJ-derived TSV with those from an original TSV.

The USJ-derived TSV (from usj2tsv.py) may have degraded footnote styling
because the fq/fqa distinction is partially lost during USJ generation.
The original bsb_tables TSV has the correct <i> tags from the original
fq/fqa styling.

This script matches rows by (VerseId + Strong's number + BSB text) and
overwrites the footnotes column with the original TSV's version.

Can be run independently of merge_tsv.py — either before or after it.
"""

import argparse
import csv
import sys
from collections import defaultdict


# Column indices in the 23-column TSV
COL_STRHEB = 10
COL_STRGRK = 11
COL_VERSEID = 12
COL_BSB = 18
COL_FOOTNOTES = 21

PLACEHOLDERS = {'-', '. . .', 'vvv', ''}


def normalize_bsb(text):
    """Normalize BSB text for matching: treat placeholders as empty."""
    t = text.strip()
    return '' if t in PLACEHOLDERS else t


def make_key(verse_id, strongs, bsb_text):
    return (verse_id.strip(), strongs.strip(), normalize_bsb(bsb_text))


def propagate_verse_id(rows):
    result = []
    current_vid = ""
    for row in rows:
        if row[COL_VERSEID].strip():
            current_vid = row[COL_VERSEID].strip()
        result.append((row, current_vid))
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Replace footnotes in USJ-derived TSV with originals")
    parser.add_argument("usj_tsv",
        help="USJ-derived TSV (from usj2tsv.py or merge_tsv.py)")
    parser.add_argument("original_tsv",
        help="Original bsb_tables.tsv with correct footnote styling")
    parser.add_argument("-o", "--output", default="-",
        help="Output TSV file (default: stdout)")
    args = parser.parse_args()

    # ----- Read input files -----
    def read_tsv(path):
        for encoding in ['utf-8', 'utf-16']:
            try:
                with open(path, encoding=encoding) as f:
                    f.readline()
                    f.seek(0)
                    reader = csv.reader(f, delimiter="\t")
                    header = next(reader)
                    rows = [r for r in reader]
                    print(f"Read {len(rows)} rows from {path} ({encoding})",
                          file=sys.stderr)
                    return header, rows
            except (UnicodeDecodeError, UnicodeError):
                continue
        sys.exit(f"Could not read {path}")

    usj_header, usj_rows = read_tsv(args.usj_tsv)
    orig_header, orig_rows = read_tsv(args.original_tsv)

    # ----- Build index from original rows -----
    orig_with_vid = propagate_verse_id(orig_rows)
    orig_index = defaultdict(list)
    for i, (row, vid) in enumerate(orig_with_vid):
        strongs = row[COL_STRHEB].strip() or row[COL_STRGRK].strip()
        bsb_text = row[COL_BSB].strip()
        if not strongs and not bsb_text:
            continue  # skip padding rows
        key = make_key(vid, strongs, bsb_text)
        orig_index[key].append(i)

    # ----- Match and replace footnotes -----
    match_counters = defaultdict(int)
    replaced = 0
    unmatched_with_fn = 0

    usj_with_vid = propagate_verse_id(usj_rows)

    for usj_row, vid in usj_with_vid:
        strongs = usj_row[COL_STRHEB].strip() or usj_row[COL_STRGRK].strip()
        bsb_text = usj_row[COL_BSB].strip()
        if not strongs and not bsb_text:
            continue  # skip padding rows

        key = make_key(vid, strongs, bsb_text)
        candidates = orig_index.get(key, [])
        pos = match_counters[key]

        if pos < len(candidates):
            orig_idx = candidates[pos]
            match_counters[key] += 1
            orig_fn = orig_rows[orig_idx][COL_FOOTNOTES]
            if orig_fn or usj_row[COL_FOOTNOTES]:
                usj_row[COL_FOOTNOTES] = orig_fn
                if orig_fn:
                    replaced += 1
        else:
            if usj_row[COL_FOOTNOTES]:
                unmatched_with_fn += 1

    print(f"Footnotes replaced: {replaced}", file=sys.stderr)
    if unmatched_with_fn:
        print(f"WARNING: {unmatched_with_fn} rows with footnotes had no match "
              f"in original (kept USJ version)", file=sys.stderr)

    # ----- Write output -----
    if args.output == "-":
        out = sys.stdout
    else:
        out = open(args.output, "w", encoding="utf-8", newline="")

    writer = csv.writer(out, delimiter="\t")
    writer.writerow(usj_header)
    for row in usj_rows:
        writer.writerow(row)

    if args.output != "-":
        out.close()
        print(f"Written to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
