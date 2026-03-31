#!/usr/bin/python3
"""Verify roundtrip: merged TSV -> bsb2usfm.py -> USJ -> diff against originals.

This script feeds a merged TSV through the forward converter (bsb2usfm.py)
with Strong's options and then compares the regenerated USJ files against
the original USJ files to detect differences.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from glob import glob


def deep_compare(a, b, path="$"):
    """Recursively compare two JSON structures, returning first difference found."""
    if type(a) != type(b):
        return f"{path}: type mismatch {type(a).__name__} vs {type(b).__name__}"

    if isinstance(a, dict):
        keys_a = set(a.keys())
        keys_b = set(b.keys())
        if keys_a != keys_b:
            extra_a = keys_a - keys_b
            extra_b = keys_b - keys_a
            parts = []
            if extra_a:
                parts.append(f"extra in original: {extra_a}")
            if extra_b:
                parts.append(f"extra in regenerated: {extra_b}")
            return f"{path}: key mismatch - {', '.join(parts)}"
        for k in a:
            diff = deep_compare(a[k], b[k], f"{path}.{k}")
            if diff:
                return diff

    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length mismatch {len(a)} vs {len(b)}"
        for i in range(len(a)):
            diff = deep_compare(a[i], b[i], f"{path}[{i}]")
            if diff:
                return diff

    elif isinstance(a, str):
        # Normalize whitespace for comparison
        na = " ".join(a.split())
        nb = " ".join(b.split())
        if na != nb:
            return f"{path}: string mismatch {a!r} vs {b!r}"

    elif a != b:
        return f"{path}: value mismatch {a!r} vs {b!r}"

    return None


def extract_book_code(filename):
    """Extract the book code from a USJ filename.

    Filenames: 01GENBSB_..., 091SABSB_..., 471COBSB_...
    The prefix is always 2 digits, then the book code, then 'BSB'.
    Book codes may contain digits (e.g. 1SA, 2CO, 3JN).
    """
    basename = os.path.basename(filename)
    # Strip the 2-digit prefix
    rest = basename[2:]
    # Find 'BSB' and take everything before it
    idx = rest.find("BSB")
    if idx <= 0:
        return ""
    return rest[:idx]


def main():
    parser = argparse.ArgumentParser(
        description="Verify roundtrip: merged TSV -> USJ -> diff")
    parser.add_argument("merged_tsv",
        help="Merged TSV file (from merge_tsv.py)")
    parser.add_argument("original_usj_dir",
        help="Directory with original USJ files")
    parser.add_argument("-o", "--output-dir", default=None,
        help="Directory for regenerated USJ (default: temp dir)")
    parser.add_argument("-f", "--fnotes", default=None,
        help="Footnote styling TSV (passed to bsb2usfm.py)")
    parser.add_argument("-n", "--names", default=None,
        help="BookNames.xml (passed to bsb2usfm.py)")
    parser.add_argument("-b", "--book", action="append", default=None,
        help="Only verify specific book(s)")
    parser.add_argument("-v", "--verbose", action="store_true",
        help="Show full diff details")
    args = parser.parse_args()

    # Determine output directory
    if args.output_dir:
        outdir = args.output_dir
        os.makedirs(outdir, exist_ok=True)
    else:
        outdir = tempfile.mkdtemp(prefix="verify_usj_")

    print(f"Regenerating USJ files in {outdir}...", file=sys.stderr)

    # Build bsb2usfm.py command — look in same dir, then in example/ subdir
    script_dir = os.path.dirname(os.path.abspath(__file__))
    bsb2usfm = os.path.join(script_dir, "bsb2usfm.py")
    if not os.path.exists(bsb2usfm):
        bsb2usfm = os.path.join(script_dir, "example", "bsb2usfm.py")
    if not os.path.exists(bsb2usfm):
        sys.exit(f"Cannot find bsb2usfm.py (looked in {script_dir} and {script_dir}/example)")

    cmd = [
        sys.executable, bsb2usfm,
        args.merged_tsv,
        "-S", "-P", "-B",
        "-o", os.path.join(outdir, "^%BSB_full_strongs.usj"),
    ]
    if args.fnotes:
        cmd.extend(["-f", args.fnotes])
    if args.names:
        cmd.extend(["-n", args.names])
    if args.book:
        for b in args.book:
            cmd.extend(["-b", b])

    print(f"Running: {' '.join(cmd)}", file=sys.stderr)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"bsb2usfm.py failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    if result.stderr:
        print(result.stderr, file=sys.stderr)

    # Compare regenerated vs original
    orig_files = sorted(glob(os.path.join(args.original_usj_dir, "*.usj")))
    regen_files = sorted(glob(os.path.join(outdir, "*.usj")))

    # Build map of book code -> file path
    orig_map = {}
    for f in orig_files:
        code = extract_book_code(f)
        if code:
            orig_map[code] = f

    regen_map = {}
    for f in regen_files:
        code = extract_book_code(f)
        if code:
            regen_map[code] = f

    # Compare
    pass_count = 0
    fail_count = 0
    skip_count = 0

    for code in sorted(orig_map.keys()):
        if args.book and code not in args.book:
            continue
        if code not in regen_map:
            print(f"  SKIP {code}: no regenerated file")
            skip_count += 1
            continue

        with open(orig_map[code], encoding="utf-8") as f:
            orig = json.load(f)
        with open(regen_map[code], encoding="utf-8") as f:
            regen = json.load(f)

        diff = deep_compare(orig, regen)
        if diff:
            print(f"  FAIL {code}: {diff}")
            fail_count += 1
        else:
            if args.verbose:
                print(f"  PASS {code}")
            pass_count += 1

    print(f"\nResults: {pass_count} passed, {fail_count} failed, "
          f"{skip_count} skipped")

    if fail_count == 0 and skip_count == 0:
        print("All books match!")
    elif fail_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
