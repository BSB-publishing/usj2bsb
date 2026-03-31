#!/usr/bin/python3
"""Insert missing word rows from an original TSV into a USJ-derived TSV.

When usj2tsv.py is run against the 'strongs' variant (instead of
'strongs_full'), placeholder words (-, '. . .', vvv) are absent because
they were generated with the -P flag.  This script finds word rows present
in the original TSV but missing from the USJ-derived TSV and inserts them
at the correct position within each verse, using BSB Sort order.

Can be run independently of the other merge scripts.
"""

import argparse
import csv
import sys
from collections import defaultdict


# Column indices in the 23-column TSV
COL_BSBSORT = 2
COL_STRHEB = 10
COL_STRGRK = 11
COL_VERSEID = 12
COL_BSB = 18


def is_content_row(row):
    """A content row has a Strong's number or BSB text."""
    return bool(row[COL_STRHEB].strip() or row[COL_STRGRK].strip() or
                row[COL_BSB].strip())


def propagate_verse_id(rows):
    """Return list of (row, effective_verse_id) tuples."""
    result = []
    current_vid = ""
    for row in rows:
        if row[COL_VERSEID].strip():
            current_vid = row[COL_VERSEID].strip()
        result.append((row, current_vid))
    return result


def group_by_verse(rows_with_vid):
    """Group content rows by verse ID, preserving order.

    Returns: ordered list of (verse_id, [rows]) and a map of
    verse_id -> [padding_rows].
    """
    verses = []
    padding = defaultdict(list)
    current_vid = ""
    current_rows = []

    for row, vid in rows_with_vid:
        if not is_content_row(row):
            padding[vid].append(row)
            continue
        if vid != current_vid:
            if current_vid and current_rows:
                verses.append((current_vid, current_rows))
            current_vid = vid
            current_rows = []
        current_rows.append(row)

    if current_vid and current_rows:
        verses.append((current_vid, current_rows))

    return verses, padding


def make_key(row):
    """Create a match key from a content row."""
    strongs = row[COL_STRHEB].strip() or row[COL_STRGRK].strip()
    bsb_text = row[COL_BSB].strip()
    return (strongs, bsb_text)


def main():
    parser = argparse.ArgumentParser(
        description="Insert missing word rows from original TSV")
    parser.add_argument("usj_tsv",
        help="USJ-derived TSV (from usj2tsv.py)")
    parser.add_argument("original_tsv",
        help="Original bsb_tables.tsv with all word rows")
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

    # ----- Group by verse -----
    usj_with_vid = propagate_verse_id(usj_rows)
    orig_with_vid = propagate_verse_id(orig_rows)

    usj_verses, usj_padding = group_by_verse(usj_with_vid)
    orig_verses, orig_padding = group_by_verse(orig_with_vid)

    # Build verse lookup for original
    orig_verse_map = {vid: rows for vid, rows in orig_verses}

    # ----- Process each verse -----
    output_rows = []
    inserted = 0
    verses_processed = 0

    for vid, usj_word_rows in usj_verses:
        verses_processed += 1
        orig_word_rows = orig_verse_map.get(vid, [])

        if not orig_word_rows:
            # No original data for this verse, emit as-is
            output_rows.extend(usj_word_rows)
            for pad in usj_padding.get(vid, []):
                output_rows.append(pad)
            continue

        # Build a set of keys present in USJ, with positional counters
        usj_key_counts = defaultdict(int)
        for row in usj_word_rows:
            key = make_key(row)
            usj_key_counts[key] += 1

        # Find which original rows are missing from USJ
        # Walk original rows and check against USJ key counts
        remaining_counts = dict(usj_key_counts)
        missing_orig_indices = []
        for i, row in enumerate(orig_word_rows):
            key = make_key(row)
            if remaining_counts.get(key, 0) > 0:
                remaining_counts[key] -= 1
            else:
                missing_orig_indices.append(i)

        if not missing_orig_indices:
            # Nothing missing, emit USJ rows as-is
            output_rows.extend(usj_word_rows)
            for pad in usj_padding.get(vid, []):
                output_rows.append(pad)
            continue

        # Interleave: walk original order, emit USJ row when matched,
        # emit original row when it's a missing one
        usj_iter_counts = defaultdict(int)
        usj_by_key = defaultdict(list)
        for row in usj_word_rows:
            key = make_key(row)
            usj_by_key[key].append(row)

        missing_set = set(missing_orig_indices)
        usj_consumed = defaultdict(int)

        for i, orig_row in enumerate(orig_word_rows):
            if i in missing_set:
                # This row is missing from USJ — insert the original row
                output_rows.append(orig_row)
                inserted += 1
            else:
                # This row exists in USJ — emit the USJ version
                key = make_key(orig_row)
                pos = usj_consumed[key]
                if pos < len(usj_by_key[key]):
                    output_rows.append(usj_by_key[key][pos])
                    usj_consumed[key] += 1
                else:
                    # Shouldn't happen, but fall back to original
                    output_rows.append(orig_row)

        # Emit padding rows
        for pad in orig_padding.get(vid, []):
            output_rows.append(pad)

    print(f"Verses processed: {verses_processed}", file=sys.stderr)
    print(f"Missing word rows inserted: {inserted}", file=sys.stderr)
    print(f"Total output rows: {len(output_rows)}", file=sys.stderr)

    # ----- Write output -----
    if args.output == "-":
        out = sys.stdout
    else:
        out = open(args.output, "w", encoding="utf-8", newline="")

    writer = csv.writer(out, delimiter="\t")
    writer.writerow(usj_header)
    for row in output_rows:
        writer.writerow(row)

    if args.output != "-":
        out.close()
        print(f"Written to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
