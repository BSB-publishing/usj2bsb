#!/usr/bin/python3
"""Merge a USJ-derived partial TSV with an original bsb_tables TSV.

Source-driven approach: iterates through the original source TSV row by row,
emitting each row as-is.  For content rows (with Strong's numbers), looks up
the matching USJ-derived row to copy any USJ-only improvements (VerseId).

This guarantees the output has the exact same row count and order as the
original source TSV.
"""

import argparse
import csv
import sys
from collections import defaultdict


# Column indices in the 23-column TSV
COL_HEBSORT = 0
COL_GRKSORT = 1
COL_BSBSORT = 2
COL_VERSE = 3
COL_LANGUAGE = 4
COL_WLC1 = 5
COL_WLC2 = 6
COL_TRANSLIT = 7
COL_PARSING1 = 8
COL_PARSING2 = 9
COL_STRHEB = 10
COL_STRGRK = 11
COL_VERSEID = 12
COL_HDG = 13
COL_CROSSREF = 14
COL_PAR = 15
COL_BEGQ = 17
COL_BSB = 18
COL_PNC = 19
COL_ENDQ = 20
COL_ENDTEXT = 22


PLACEHOLDERS = {'-', '. . .', 'vvv', ''}


def normalize_bsb(text):
    """Normalize BSB text for matching: treat placeholders as empty."""
    t = text.strip()
    return '' if t in PLACEHOLDERS else t


def make_key(verse_id, strongs, bsb_text):
    """Create a match key from verse ID, Strong's number, and BSB text."""
    return (verse_id.strip(), strongs.strip(), normalize_bsb(bsb_text))


def is_padding_row(row):
    """A padding row has sort/verse/language values but no content."""
    return (not row[COL_BSB].strip() and
            not row[COL_STRHEB].strip() and
            not row[COL_STRGRK].strip())


def propagate_verse_id(rows):
    """Return a list of (row, effective_verse_id) tuples.

    VerseId only appears on the first word of each verse; propagate it
    to subsequent rows in the same verse.
    """
    result = []
    current_vid = ""
    for row in rows:
        if row[COL_VERSEID].strip():
            current_vid = row[COL_VERSEID].strip()
        result.append((row, current_vid))
    return result


TRAILING_PNC = set(".,;:!?")


def strip_bracket_quotes(text):
    """Strip [''] and trailing punctuation from BSB text for matching.

    Example: " his.[''] " -> ("his", "['']")
    The bracket-quote marker uses U+2019 RIGHT SINGLE QUOTATION MARK.
    """
    bq = "[\u2019\u2019]"  # [''] - two right single curly quotes
    if bq in text:
        cleaned = text.replace(bq, "").strip()
        # Also strip trailing punctuation that was before the bracket-quote
        while cleaned and cleaned[-1] in TRAILING_PNC:
            cleaned = cleaned[:-1]
        return cleaned.strip(), bq
    return text, ""


def build_usj_index(usj_rows_with_vid):
    """Build index from (VerseId, Strong's, norm_bsb) -> list of (usj_idx, usj_row).

    Indexes all USJ rows that have either a Strong's number or BSB text.
    Also indexes bracket-quote-stripped variants as alternate keys.
    """
    index = defaultdict(list)
    for i, (row, vid) in enumerate(usj_rows_with_vid):
        strongs = row[COL_STRHEB].strip() or row[COL_STRGRK].strip()
        bsb_text = row[COL_BSB].strip()
        if not strongs and not bsb_text:
            continue  # skip USJ padding rows
        key = make_key(vid, strongs, bsb_text)
        index[key].append((i, row))
        # Also index bracket-quote-stripped variant
        clean_bsb, bq = strip_bracket_quotes(bsb_text)
        if bq:
            alt_key = make_key(vid, strongs, clean_bsb)
            if alt_key != key:
                index[alt_key].append((i, row))
    return index


def _consume_usj(usj_index, usj_consume, usj_consumed, key):
    """Try to consume the next USJ row for the given key.

    Returns (usj_idx, usj_row) if found, else None.
    """
    candidates = usj_index.get(key)
    if not candidates:
        return None
    pos = usj_consume[key]
    if pos >= len(candidates):
        return None
    usj_consume[key] = pos + 1
    usj_idx, usj_row = candidates[pos]
    usj_consumed.add(usj_idx)
    return (usj_idx, usj_row)


def main():
    parser = argparse.ArgumentParser(
        description="Merge USJ-derived TSV with original source TSV")
    parser.add_argument("usj_tsv",
        help="USJ-derived partial TSV (from usj2tsv.py)")
    parser.add_argument("original_tsv",
        help="Original bsb_tables.tsv")
    parser.add_argument("-o", "--output", default="-",
        help="Output merged TSV file (default: stdout)")
    parser.add_argument("--log",
        help="Write detailed merge log to this file")
    args = parser.parse_args()

    # ----- Open log file -----
    logf = open(args.log, "w", encoding="utf-8") if args.log else None
    log_counts = defaultdict(int)

    def log(msg, count_key=None):
        if logf:
            logf.write(msg + "\n")
        if count_key:
            log_counts[count_key] += 1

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

    log("=" * 80)
    log("MERGE LOG")
    log("=" * 80)
    log(f"USJ-derived TSV: {args.usj_tsv} ({len(usj_rows)} rows)")
    log(f"Original TSV: {args.original_tsv} ({len(orig_rows)} rows)")
    log("")

    # ----- Build USJ index -----
    usj_with_vid = propagate_verse_id(usj_rows)
    usj_index = build_usj_index(usj_with_vid)
    usj_consume = defaultdict(int)
    usj_consumed = set()

    # ----- Source-driven merge -----
    orig_with_vid = propagate_verse_id(orig_rows)
    merged_rows = []
    matched = 0
    padding_count = 0
    nostrongs_count = 0
    unmatched_content = 0

    for orig_idx, (orig_row, vid) in enumerate(orig_with_vid):
        output_row = list(orig_row)  # always start with a copy of source

        strongs = orig_row[COL_STRHEB].strip() or orig_row[COL_STRGRK].strip()
        bsb_text = orig_row[COL_BSB].strip()

        # --- Classify row ---
        if is_padding_row(orig_row):
            padding_count += 1
            merged_rows.append(output_row)
            continue

        if not strongs:
            nostrongs_count += 1
            merged_rows.append(output_row)
            continue

        # --- Content row: look up matching USJ row ---
        key = make_key(vid, strongs, bsb_text)
        usj_match = _consume_usj(usj_index, usj_consume, usj_consumed, key)

        # Try alternate key: placeholder-stripped
        # (e.g. source has "( -" which normalizes to "(", USJ has just "(")
        if usj_match is None:
            norm_bsb = normalize_bsb(bsb_text)
            if norm_bsb != bsb_text.strip():
                alt_key = make_key(vid, strongs, norm_bsb)
                if alt_key != key:
                    usj_match = _consume_usj(usj_index, usj_consume,
                                             usj_consumed, alt_key)

        if usj_match is not None:
            usj_idx, usj_row = usj_match
            matched += 1

            # Copy VerseId from USJ if source lacks it
            usj_vid = usj_row[COL_VERSEID].strip()
            orig_vid = orig_row[COL_VERSEID].strip()
            if usj_vid and not orig_vid:
                output_row[COL_VERSEID] = usj_row[COL_VERSEID]
                log(f"INFO:VERSEID_ADDED [{vid}] USJ adds VerseId="
                    f"{usj_vid!r} (source empty)  "
                    f"(BSB={bsb_text!r}, Strong={strongs})",
                    count_key="info_verseid_added")

            # Log notable differences between USJ and source for diagnostics
            usj_crossref = usj_row[COL_CROSSREF].strip() if len(usj_row) > COL_CROSSREF else ""
            orig_crossref = orig_row[COL_CROSSREF].strip() if len(orig_row) > COL_CROSSREF else ""
            if usj_crossref and orig_crossref and usj_crossref != orig_crossref:
                log(f"DIFF:Crossref [{vid}] usj={usj_crossref!r} vs "
                    f"orig={orig_crossref!r}  (BSB={bsb_text!r}, Strong={strongs})",
                    count_key="diff_Crossref")

            usj_endtext = usj_row[COL_ENDTEXT].strip() if len(usj_row) > COL_ENDTEXT else ""
            orig_endtext = orig_row[COL_ENDTEXT].strip() if len(orig_row) > COL_ENDTEXT else ""
            if usj_endtext and orig_endtext and usj_endtext != orig_endtext:
                log(f"DIFF:EndText [{vid}] usj={usj_endtext!r} vs "
                    f"orig={orig_endtext!r}  (BSB={bsb_text!r}, Strong={strongs})",
                    count_key="diff_EndText")
        else:
            unmatched_content += 1
            log(f"WARNING:NO_USJ_MATCH [{vid}] Source row {orig_idx+2} has "
                f"no USJ match  (Strong={strongs}, BSB={bsb_text!r})",
                count_key="warning_no_usj_match")

        merged_rows.append(output_row)

    # ----- Post-loop: check for unconsumed USJ rows -----
    unconsumed_usj = []
    for i, (usj_row, vid) in enumerate(usj_with_vid):
        if i in usj_consumed:
            continue
        strongs = usj_row[COL_STRHEB].strip() or usj_row[COL_STRGRK].strip()
        bsb = usj_row[COL_BSB].strip()
        if strongs or bsb:
            unconsumed_usj.append((vid, strongs, bsb, i))
    for vid, strongs, bsb, idx in unconsumed_usj:
        log(f"INFO:UNCONSUMED_USJ [{vid}] USJ row {idx+2} not consumed  "
            f"(Strong={strongs!r}, BSB={bsb!r})",
            count_key="info_unconsumed_usj")

    # ----- Summary -----
    print(f"Matched: {matched}, Padding: {padding_count}, "
          f"No-strongs: {nostrongs_count}, "
          f"Unmatched content: {unmatched_content}, "
          f"Total: {len(merged_rows)}", file=sys.stderr)

    log("")
    log("=" * 80)
    log("SUMMARY")
    log("=" * 80)
    log(f"Source rows: {len(orig_rows)}")
    log(f"USJ rows: {len(usj_rows)}")
    log(f"Output rows: {len(merged_rows)}")
    log(f"  Padding (emitted as-is): {padding_count}")
    log(f"  No-strongs (emitted as-is): {nostrongs_count}")
    log(f"  Content matched to USJ: {matched}")
    log(f"  Content with no USJ match: {unmatched_content}")
    log(f"  Unconsumed USJ rows: {len(unconsumed_usj)}")
    log("")
    log("--- Diffs (USJ vs source, informational) ---")
    diff_count = sum(v for k, v in log_counts.items() if k.startswith("diff_"))
    if diff_count:
        for k in sorted(log_counts):
            if k.startswith("diff_"):
                label = k.replace("diff_", "")
                log(f"  {label}: {log_counts[k]}")
    else:
        log("  None")
    log("")
    log("--- Info ---")
    info_count = sum(v for k, v in log_counts.items() if k.startswith("info_"))
    if info_count:
        for k in sorted(log_counts):
            if k.startswith("info_"):
                label = k.replace("info_", "").upper()
                log(f"  {label}: {log_counts[k]}")
    else:
        log("  None")
    log("")
    log("--- Warnings ---")
    warn_count = sum(v for k, v in log_counts.items() if k.startswith("warning_"))
    if warn_count:
        for k in sorted(log_counts):
            if k.startswith("warning_"):
                label = k.replace("warning_", "").upper()
                log(f"  {label}: {log_counts[k]}")
    else:
        log("  None")

    if logf:
        logf.close()
        print(f"Log written to {args.log}", file=sys.stderr)

    # ----- Write output -----
    if args.output == "-":
        out = sys.stdout
    else:
        out = open(args.output, "w", encoding="utf-8", newline="")

    writer = csv.writer(out, delimiter="\t")
    writer.writerow(orig_header)
    for row in merged_rows:
        writer.writerow(row)

    if args.output != "-":
        out.close()
        print(f"Written to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
