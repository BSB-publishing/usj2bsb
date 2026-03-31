#!/usr/bin/python3
"""Convert USJ Bible files (strongs_full variant) back to TSV format.

Reads all .usj files from a directory and produces a single TSV with the
same 23-column structure as bsb_tables.tsv.  Columns that require original-
language data (Hebrew/Greek text, transliteration, parsing, word order) are
left blank — use merge_tsv.py to fill those from an original source TSV.
"""

import argparse
import csv
import json
import os
import re
import sys
from glob import glob


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

HEADER = [
    "Heb Sort", "Greek Sort", "BSB Sort", "Verse", "Language",
    "WLC / Nestle Base TR RP WH NE NA SBL",
    "WLC / Nestle Base {TR} \u29fcRP\u29fd (WH) \u3008NE\u3009 [NA] \u2039SBL\u203a [[ECM]]",
    "Translit", "Parsing", "Parsing", "Str Heb", "Str Grk",
    "VerseId", "Hdg", "Crossref", "Par", "Space", "begQ",
    " BSB version ", "pnc", "endQ", "footnotes", "End text",
]

# Column indices (for updating rows after emission)
COL_HDG = 13
COL_CROSSREF = 14
COL_PAR = 15
COL_BEGQ = 17
COL_BSB = 18
COL_PNC = 19
COL_ENDQ = 20
COL_FOOTNOTES = 21
COL_ENDTEXT = 22

# Reverse mapping: USJ paragraph marker -> TSV HTML class for Par column
MARKER_TO_PAR = {
    "p":   '<p class=|reg|>',
    "q1":  '<p class=|indent1|>',
    "q2":  '<p class=|indent2|>',
    "pmo": '<p class=|tab1stline|>',
    "pc":  '<p class=|inscrip|>',
    "qr":  '<p class=|selah|>',
    "li1": '<p class=|list1|>',
    "li2": '<p class=|list2|>',
}

# Combined b + marker -> Par HTML
B_MARKER_TO_PAR = {
    "q1":  '<p class=|indent1stline|>',
    "pmo": '<p class=|tab1|>',
    "li1": '<p class=|list1stline|>',
}

# Marker -> Hdg column HTML class
MARKER_TO_HDG = {
    "s1": "hdg",
    "s2": "subhdg",
    "ms": "suphdg",
    "mr": "pshdg",
    "d":  "pshdg",
}

# Red-letter combined: paragraph marker + wj at paragraph level
RED_PAR = {
    "q1":  '<p class=|indentred1|>',
    "q2":  '<p class=|indentred2|>',
    "pmo": '<p class=|tab1stlinered|>',
}

B_RED_PAR = {
    "q1": '<p class=|indent1stlinered|>',
}

# Book code -> display name for VerseId
BOOKNAMES = [
    "Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy",
    "Joshua", "Judges", "Ruth", "1 Samuel", "2 Samuel",
    "1 Kings", "2 Kings", "1 Chronicles", "2 Chronicles", "Ezra",
    "Nehemiah", "Esther", "Job", "Psalm", "Proverbs",
    "Ecclesiastes", "Song of Solomon", "Isaiah", "Jeremiah", "Lamentations",
    "Ezekiel", "Daniel", "Hosea", "Joel", "Amos",
    "Obadiah", "Jonah", "Micah", "Nahum", "Habakkuk",
    "Zephaniah", "Haggai", "Zechariah", "Malachi",
    "Matthew", "Mark", "Luke", "John", "Acts",
    "Romans", "1 Corinthians", "2 Corinthians", "Galatians", "Ephesians",
    "Philippians", "Colossians", "1 Thessalonians", "2 Thessalonians",
    "1 Timothy", "2 Timothy", "Titus", "Philemon", "Hebrews",
    "James", "1 Peter", "2 Peter", "1 John", "2 John",
    "3 John", "Jude", "Revelation",
]

ALLBOOKS = [
    "GEN", "EXO", "LEV", "NUM", "DEU", "JOS", "JDG", "RUT",
    "1SA", "2SA", "1KI", "2KI", "1CH", "2CH", "EZR", "NEH",
    "EST", "JOB", "PSA", "PRO", "ECC", "SNG", "ISA", "JER",
    "LAM", "EZK", "DAN", "HOS", "JOL", "AMO", "OBA", "JON",
    "MIC", "NAM", "HAB", "ZEP", "HAG", "ZEC", "MAL",
    "MAT", "MRK", "LUK", "JHN", "ACT", "ROM", "1CO", "2CO",
    "GAL", "EPH", "PHP", "COL", "1TH", "2TH", "1TI", "2TI",
    "TIT", "PHM", "HEB", "JAS", "1PE", "2PE", "1JN", "2JN",
    "3JN", "JUD", "REV",
]

CODE_TO_NAME = {ALLBOOKS[i]: BOOKNAMES[i] for i in range(len(ALLBOOKS))}

# NT book codes (index 39 onward: MAT through REV)
NT_BOOKS = set(ALLBOOKS[39:])

# Book name -> lowercase URL path segment used in cross-reference hrefs
BOOK_TO_URL = {
    "Genesis": "genesis", "Exodus": "exodus", "Leviticus": "leviticus",
    "Numbers": "numbers", "Deuteronomy": "deuteronomy", "Joshua": "joshua",
    "Judges": "judges", "Ruth": "ruth", "1 Samuel": "1_samuel",
    "2 Samuel": "2_samuel", "1 Kings": "1_kings", "2 Kings": "2_kings",
    "1 Chronicles": "1_chronicles", "2 Chronicles": "2_chronicles",
    "Ezra": "ezra", "Nehemiah": "nehemiah", "Esther": "esther",
    "Job": "job", "Psalm": "psalms", "Proverbs": "proverbs",
    "Ecclesiastes": "ecclesiastes", "Song of Solomon": "songs",
    "Isaiah": "isaiah", "Jeremiah": "jeremiah", "Lamentations": "lamentations",
    "Ezekiel": "ezekiel", "Daniel": "daniel", "Hosea": "hosea",
    "Joel": "joel", "Amos": "amos", "Obadiah": "obadiah",
    "Jonah": "jonah", "Micah": "micah", "Nahum": "nahum",
    "Habakkuk": "habakkuk", "Zephaniah": "zephaniah", "Haggai": "haggai",
    "Zechariah": "zechariah", "Malachi": "malachi",
    "Matthew": "matthew", "Mark": "mark", "Luke": "luke",
    "John": "john", "Acts": "acts", "Romans": "romans",
    "1 Corinthians": "1_corinthians", "2 Corinthians": "2_corinthians",
    "Galatians": "galatians", "Ephesians": "ephesians",
    "Philippians": "philippians", "Colossians": "colossians",
    "1 Thessalonians": "1_thessalonians", "2 Thessalonians": "2_thessalonians",
    "1 Timothy": "1_timothy", "2 Timothy": "2_timothy",
    "Titus": "titus", "Philemon": "philemon", "Hebrews": "hebrews",
    "James": "james", "1 Peter": "1_peter", "2 Peter": "2_peter",
    "1 John": "1_john", "2 John": "2_john", "3 John": "3_john",
    "Jude": "jude", "Revelation": "revelation",
}

# Punctuation characters that attach to the previous word's pnc column
PUNCTUATION = set(".,;:!?)")

# Quote characters
OPEN_QUOTES = set('\u201c\u2018(')  # left double, left single, open paren
CLOSE_QUOTES = set('\u201d\u2019')  # right double, right single


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def flatten_content(content):
    """Flatten a USJ content list to plain text."""
    parts = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            parts.append(flatten_content(item.get("content", [])))
    return "".join(parts)


def ref_to_href(loc_str, display_text):
    """Convert a USJ ref loc string + display text to an HTML href path.

    loc_str: e.g. "JHN 1:1-5", "HEB 11:1-3", "RUT 4:18-22"
    display_text: e.g. "John 1:1-5"
    Returns: e.g. "../john/1.htm", "../ruth/4.htm#18"
    """
    m = re.match(r"([A-Z0-9]+)\s+(\d+):(\d+)", loc_str or "")
    if not m:
        return ""
    code = m.group(1)
    chapter = m.group(2)
    verse = int(m.group(3))
    name = CODE_TO_NAME.get(code, "")
    url_seg = BOOK_TO_URL.get(name, name.lower())
    href = f"../{url_seg}/{chapter}.htm"
    if verse > 1:
        href += f"#{verse}"
    return href


def empty_row():
    """Return a blank 23-element list."""
    return [""] * len(HEADER)


# ---------------------------------------------------------------------------
# Inter-word string parser
# ---------------------------------------------------------------------------

def parse_inter_word(text):
    """Parse a plain string between word elements into pnc/begQ/endQ/end_text.

    Returns dict with keys: pnc, endQ, begQ, end_text (all strings).
    pnc and endQ attach to the *previous* word row.
    begQ attaches to the *next* word row.
    end_text is for closing tags like </span>.
    """
    result = {"pnc": "", "endQ": "", "begQ": "", "end_text": ""}
    if not text:
        return result

    i = 0
    n = len(text)

    # Skip leading whitespace
    while i < n and text[i] == ' ':
        i += 1

    # Collect punctuation for previous word
    while i < n and text[i] in PUNCTUATION:
        result["pnc"] += text[i]
        i += 1

    # Check for em-dash (may be surrounded by spaces)
    if i < n and text[i] in ('\u2014', '\u2013'):
        # Capture dash with surrounding spaces
        dash = ""
        # Look back for space
        if i > 0 and text[i - 1] == ' ':
            dash = " "
        dash += text[i]
        i += 1
        # Skip trailing space after dash
        if i < n and text[i] == ' ':
            dash += " "
            i += 1
        if not result["pnc"]:
            result["pnc"] = dash
        else:
            result["pnc"] += dash

    # Collect closing quotes for previous word
    while i < n and text[i] in CLOSE_QUOTES:
        result["endQ"] += text[i]
        i += 1

    # Collect punctuation after closing quotes (e.g. "? or "!)
    while i < n and text[i] in PUNCTUATION:
        result["pnc"] += text[i]
        i += 1

    # Check for closing tags
    while i < n and text[i] == '<':
        tag_end = text.find('>', i)
        if tag_end == -1:
            break
        tag = text[i:tag_end + 1]
        result["end_text"] += tag
        i = tag_end + 1

    # Skip spaces between close and open
    while i < n and text[i] == ' ':
        i += 1

    # Collect opening quotes for next word
    while i < n and text[i] in OPEN_QUOTES:
        result["begQ"] += text[i]
        i += 1

    return result


# ---------------------------------------------------------------------------
# Footnote reconstruction
# ---------------------------------------------------------------------------

def reconstruct_footnote(note_element):
    """Convert a USJ note element to TSV footnote text.

    Skips the fr (verse reference) marker.
    ft markers -> plain text; fq/fqa markers -> <i>text</i>;
    fv markers -> <span class=|fnv|>text</span>.
    """
    parts = []
    for item in note_element.get("content", []):
        if not isinstance(item, dict):
            continue
        marker = item.get("marker", "")
        if marker == "fr":
            continue
        content_text = _flatten_note_content(item.get("content", []))
        if marker in ("fqa", "fq"):
            parts.append(f"<i>{content_text}</i>")
        elif marker == "fv":
            parts.append(f'<span class=|fnv|>{content_text}</span>')
        else:
            parts.append(content_text)
    return "".join(parts)


def _flatten_note_content(content):
    """Flatten note char content, handling nested refs and fv."""
    parts = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            t = item.get("type", "")
            if t == "ref":
                parts.append(flatten_content(item.get("content", [])))
            elif item.get("marker") == "fv":
                fv = flatten_content(item.get("content", []))
                parts.append(f'<span class=|fnv|>{fv}</span>')
            else:
                parts.append(_flatten_note_content(item.get("content", [])))
    return "".join(parts)


# ---------------------------------------------------------------------------
# Cross-reference reconstruction
# ---------------------------------------------------------------------------

def reconstruct_crossref(content):
    """Convert an 'r' paragraph content list to TSV Crossref HTML."""
    html = '<br /><span class=|cross|>'
    for item in content:
        if isinstance(item, str):
            html += item
        elif isinstance(item, dict) and item.get("type") == "ref":
            ref_text = flatten_content(item.get("content", []))
            loc = item.get("loc", "")
            href = ref_to_href(loc, ref_text)
            html += f'<a href =|{href}|>{ref_text}</a>'
    html += '</span>'
    return html


# ---------------------------------------------------------------------------
# Main processor
# ---------------------------------------------------------------------------

class USJProcessor:
    def __init__(self):
        self.rows = []
        self.bsb_sort = 0
        self.current_book = ""
        self.current_chapter = 0
        self.current_verse = 0
        self.current_verse_id = ""
        self.first_word_in_verse = True
        # Pending metadata to attach to the next word row
        self.pending_hdg = ""
        self.pending_crossref = ""
        self.pending_par = ""
        self.pending_b = False
        self.pending_begQ = ""
        # Red letter state
        self.in_wj = False
        # Track last word row index for attaching trailing punctuation/footnotes
        self.last_word_idx = None
        # Track if any word has been emitted in current paragraph content
        self.words_emitted_in_para = False

    # ----- file-level -----

    def process_file(self, filepath):
        with open(filepath, encoding="utf-8") as f:
            doc = json.load(f)
        self.process_top_content(doc.get("content", []))

    def process_top_content(self, content):
        for element in content:
            if isinstance(element, str):
                continue
            t = element.get("type", "")
            marker = element.get("marker", "")

            if t == "book":
                self.current_book = element.get("code", "")
            elif t == "chapter":
                self.current_chapter = int(element.get("number", 0))
            elif t == "para":
                self.handle_para(element)

    # ----- paragraph dispatch -----

    def handle_para(self, element):
        marker = element.get("marker", "")
        content = element.get("content", [])

        # Skip book-header paragraphs
        if marker in ("h", "toc1", "toc2", "toc3", "mt1", "mt2"):
            return

        # Blank line marker: sets flag for combined mapping
        if marker == "b":
            self.pending_b = True
            return

        # Heading paragraphs
        if marker in ("s1", "s2", "ms", "mr"):
            self.handle_heading(marker, content)
            return

        # Acrostic
        if marker == "qa":
            self.handle_acrostic(content)
            return

        # Cross-reference paragraph
        if marker == "r":
            self.pending_crossref = reconstruct_crossref(content)
            return

        # Psalm description (d) - may contain verse + words
        if marker == "d":
            if self._content_has_verse(content):
                self.pending_par = '<p class=|pshdg|>'
                self.process_para_content(content, marker)
            else:
                self.handle_heading(marker, content)
            return

        # Verse-bearing paragraphs
        self.handle_verse_para(marker, content)

    def handle_heading(self, marker, content):
        css_class = MARKER_TO_HDG.get(marker, "hdg")
        text = flatten_content(content).strip()
        self.pending_hdg += f'<p class=|{css_class}|>{text}'

    _acrostic_first = None

    def handle_acrostic(self, content):
        text = flatten_content(content).strip()
        if self._acrostic_first is None:
            self._acrostic_first = text
        else:
            self.pending_hdg += f'<p class=|acrostic|>{self._acrostic_first}<br> {text}'
            self._acrostic_first = None

    def handle_verse_para(self, marker, content):
        # Determine Par HTML, taking into account pending_b and potential wj
        has_b = self.pending_b
        self.pending_b = False

        # Check if the first char-level content is wj
        first_is_wj = self._first_char_is_wj(content)

        if first_is_wj:
            if has_b and marker in B_RED_PAR:
                par_html = B_RED_PAR[marker]
            elif marker in RED_PAR:
                par_html = RED_PAR[marker]
            else:
                # fallback: regular par + red
                base = (B_MARKER_TO_PAR.get(marker) if has_b else None) or MARKER_TO_PAR.get(marker, "")
                par_html = base
        else:
            if has_b and marker in B_MARKER_TO_PAR:
                par_html = B_MARKER_TO_PAR[marker]
            else:
                par_html = MARKER_TO_PAR.get(marker, "")

        self.pending_par += par_html
        self.words_emitted_in_para = False
        self.process_para_content(content, marker)

    # ----- content processing -----

    def process_para_content(self, content, para_marker):
        """Walk the content list of a paragraph, processing words/strings/notes."""
        for item in content:
            if isinstance(item, str):
                self._handle_inter_word_string(item)
            elif isinstance(item, dict):
                t = item.get("type", "")
                m = item.get("marker", "")

                if t == "verse":
                    self.current_verse = int(item.get("number", 0))
                    name = CODE_TO_NAME.get(self.current_book, self.current_book)
                    self.current_verse_id = f"{name} {self.current_chapter}:{self.current_verse}"
                    self.first_word_in_verse = True

                elif t == "char" and m == "w":
                    self._emit_word(item)

                elif t == "char" and m == "wj":
                    self._handle_wj(item, para_marker)

                elif t == "char" and m == "rb":
                    # Reverse interlinear — treat like w but use gloss if present
                    self._emit_word(item)

                elif t == "note":
                    fn_text = reconstruct_footnote(item)
                    if self.last_word_idx is not None and fn_text:
                        self.rows[self.last_word_idx][COL_FOOTNOTES] = fn_text

    def _handle_inter_word_string(self, text):
        """Parse a plain string between elements and distribute to columns.

        Handles three cases:
        1. Pure punctuation/quotes (e.g. ', ', '."') → attach to prev/next word
        2. Punctuation + English text + punctuation (e.g. ' to them, "')
           → attach leading pnc to prev word, emit text row, pending begQ
        3. Just whitespace → ignore
        """
        if not text or not text.strip():
            return

        i = 0
        n = len(text)

        # --- Phase 1: Extract leading pnc/endQ for previous word ---
        # Skip leading whitespace
        while i < n and text[i] == ' ':
            i += 1

        prev_pnc = ""
        prev_endQ = ""
        prev_end_text = ""

        # Collect punctuation for previous word
        while i < n and text[i] in PUNCTUATION:
            prev_pnc += text[i]
            i += 1

        # Check for em-dash
        if i < n and text[i] in ('\u2014', '\u2013'):
            dash = ""
            if i > 0 and text[i - 1] == ' ':
                dash = " "
            dash += text[i]
            i += 1
            if i < n and text[i] == ' ':
                dash += " "
                i += 1
            prev_pnc += dash

        # Collect closing quotes for previous word
        while i < n and text[i] in CLOSE_QUOTES:
            prev_endQ += text[i]
            i += 1

        # Collect punctuation after closing quotes (e.g. "? or "!)
        while i < n and text[i] in PUNCTUATION:
            prev_pnc += text[i]
            i += 1

        # Check for closing tags
        while i < n and text[i] == '<':
            tag_end = text.find('>', i)
            if tag_end == -1:
                break
            prev_end_text += text[i:tag_end + 1]
            i = tag_end + 1

        # Attach to previous word
        if self.last_word_idx is not None:
            if prev_pnc:
                self.rows[self.last_word_idx][COL_PNC] += prev_pnc
            if prev_endQ:
                self.rows[self.last_word_idx][COL_ENDQ] += prev_endQ
            if prev_end_text:
                self.rows[self.last_word_idx][COL_ENDTEXT] += prev_end_text

        # --- Phase 2: Check for English text content ---
        # Skip whitespace
        while i < n and text[i] == ' ':
            i += 1

        # Collect opening quotes/parens before potential text
        pre_begQ = ""
        while i < n and text[i] in OPEN_QUOTES:
            pre_begQ += text[i]
            i += 1

        # Check if remaining text has word characters (letters, hyphens, etc.)
        remaining = text[i:]
        # Strip trailing whitespace for analysis
        remaining_stripped = remaining.strip()

        # Check for placeholder patterns (- or . . .) at start of remaining text.
        # These represent untranslated words and need their own text row.
        # They may be followed by trailing punctuation/quotes (e.g. '. . ., "')
        placeholder_match = None
        if remaining_stripped.startswith('. . .'):
            placeholder_match = '. . .'
        elif remaining_stripped == '-' or (remaining_stripped.startswith('-')
              and len(remaining_stripped) > 1
              and remaining_stripped[1] in (' ', ',', '.', ';', ':', '!', '?',
                                           '\u201c', '\u201d', '\u2018', '\u2019')):
            placeholder_match = '-'

        # Emit a text row if remaining text has letters OR a placeholder
        has_letters = bool(remaining_stripped) and bool(re.search(r'[A-Za-z]', remaining_stripped))
        if remaining_stripped and (has_letters or placeholder_match):
            # There's English text here — need to emit a text-only row
            trail_begQ = ""
            trail_endQ = ""
            trail_pnc = ""

            if placeholder_match and not has_letters:
                # Placeholder pattern — emit the placeholder as BSB text,
                # parse everything after it as trailing pnc/quotes
                bsb_text = placeholder_match
                after = remaining_stripped[len(placeholder_match):]
                # Parse trailing portion for pnc/endQ/begQ
                for ch in after:
                    if ch in PUNCTUATION:
                        trail_pnc += ch
                    elif ch in CLOSE_QUOTES:
                        trail_endQ += ch
                    elif ch in OPEN_QUOTES:
                        trail_begQ += ch
                    elif ch in ('\u2014', '\u2013'):
                        trail_pnc += ch
                    # skip spaces and other chars
            else:
                # Parse from the right to separate text from trailing pnc/quotes
                j = len(remaining_stripped) - 1

                # Collect trailing opening quotes (for next word)
                while j >= 0 and remaining_stripped[j] in OPEN_QUOTES:
                    trail_begQ = remaining_stripped[j] + trail_begQ
                    j -= 1

                # Skip whitespace
                while j >= 0 and remaining_stripped[j] == ' ':
                    j -= 1

                # Collect trailing closing quotes (for this text row's endQ)
                while j >= 0 and remaining_stripped[j] in CLOSE_QUOTES:
                    trail_endQ = remaining_stripped[j] + trail_endQ
                    j -= 1

                # Collect trailing punctuation (for this text row's pnc)
                while j >= 0 and remaining_stripped[j] in PUNCTUATION:
                    trail_pnc = remaining_stripped[j] + trail_pnc
                    j -= 1

                # Check for trailing em-dash (for this text row's pnc)
                if j >= 0 and remaining_stripped[j] in ('\u2014', '\u2013'):
                    trail_pnc = remaining_stripped[j] + trail_pnc
                    j -= 1

                # Skip whitespace between trailing stuff and text
                while j >= 0 and remaining_stripped[j] == ' ':
                    j -= 1

                bsb_text = remaining_stripped[:j + 1]

            if bsb_text:
                # Any pre_begQ collected earlier attaches to this text row
                if pre_begQ:
                    self.pending_begQ += pre_begQ
                self._emit_text_row(bsb_text, pnc=trail_pnc)
                # Attach endQ to the text row we just emitted
                if trail_endQ and self.last_word_idx is not None:
                    self.rows[self.last_word_idx][COL_ENDQ] = trail_endQ
                if trail_begQ:
                    self.pending_begQ += trail_begQ
            else:
                # No actual text after stripping — treat pre_begQ as pending
                if pre_begQ:
                    self.pending_begQ += pre_begQ
        else:
            # No English text — just handle remaining as begQ
            if pre_begQ:
                self.pending_begQ += pre_begQ
            # Check for any more opening quotes
            while i < n and text[i] in OPEN_QUOTES:
                self.pending_begQ += text[i]
                i += 1

    def _emit_word(self, element):
        """Emit one TSV row for a \\w char element."""
        strong = element.get("strong", "")
        bsb_text = flatten_content(element.get("content", []))

        # Determine language and Strong's columns
        if strong.startswith("H"):
            language = "Hebrew"
            str_heb = strong[1:]
            str_grk = ""
        elif strong.startswith("G"):
            language = "Greek"
            str_heb = ""
            str_grk = strong[1:]
        else:
            language = ""
            str_heb = ""
            str_grk = ""

        self.bsb_sort += 1

        row = empty_row()
        row[2] = str(self.bsb_sort)        # BSB Sort
        row[4] = language                    # Language
        row[10] = str_heb                    # Str Heb
        row[11] = str_grk                    # Str Grk
        row[18] = f" {bsb_text} "           # BSB version (space-padded)

        # VerseId on first word of verse
        if self.first_word_in_verse:
            row[12] = self.current_verse_id
            self.first_word_in_verse = False

        # Attach pending metadata
        if self.pending_hdg:
            row[COL_HDG] = self.pending_hdg
            self.pending_hdg = ""
        if self.pending_crossref:
            row[COL_CROSSREF] = self.pending_crossref
            self.pending_crossref = ""
        if self.pending_par:
            row[COL_PAR] = self.pending_par
            self.pending_par = ""
        if self.pending_begQ:
            row[COL_BEGQ] = self.pending_begQ
            self.pending_begQ = ""

        self.rows.append(row)
        self.last_word_idx = len(self.rows) - 1
        self.words_emitted_in_para = True

    def _emit_text_row(self, bsb_text, pnc=""):
        """Emit a TSV row for non-word English text (no Strong's number).

        These correspond to standalone string nodes in the USJ that contain
        English connector words like 'to them', 'He had', 'for him', etc.
        In the original TSV, they appear as rows with empty Strong's columns.
        """
        language = "Greek" if self.current_book in NT_BOOKS else "Hebrew"
        self.bsb_sort += 1

        row = empty_row()
        row[2] = str(self.bsb_sort)        # BSB Sort
        row[4] = language                    # Language
        row[18] = f" {bsb_text} "           # BSB version (space-padded)

        if pnc:
            row[COL_PNC] = pnc

        # VerseId on first word of verse
        if self.first_word_in_verse:
            row[12] = self.current_verse_id
            self.first_word_in_verse = False

        # Attach pending metadata
        if self.pending_hdg:
            row[COL_HDG] = self.pending_hdg
            self.pending_hdg = ""
        if self.pending_crossref:
            row[COL_CROSSREF] = self.pending_crossref
            self.pending_crossref = ""
        if self.pending_par:
            row[COL_PAR] = self.pending_par
            self.pending_par = ""
        if self.pending_begQ:
            row[COL_BEGQ] = self.pending_begQ
            self.pending_begQ = ""

        self.rows.append(row)
        self.last_word_idx = len(self.rows) - 1
        self.words_emitted_in_para = True

    def _handle_wj(self, element, para_marker):
        """Process a wj (red letter) char wrapper."""
        content = element.get("content", [])

        # Determine if paragraph-level or mid-paragraph wj
        is_para_level = not self.words_emitted_in_para

        if is_para_level:
            # For paragraph-level wj with combined red markers,
            # the par HTML was already set in handle_verse_para.
            # If it's a plain 'p' paragraph, we add <p class=|red|>
            if para_marker == "p" or not self.pending_par:
                self.pending_par += '<p class=|red|>'
            # Otherwise the combined marker (indentred1, etc.) is already set
        else:
            # Mid-paragraph wj: use <span class=|red|>
            self.pending_par = '<span class=|red|>'

        first_word_before = len(self.rows)
        self.in_wj = True
        self.process_para_content(content, para_marker)
        self.in_wj = False

        # For mid-paragraph wj, attach closing </span> to last word
        if not is_para_level and self.last_word_idx is not None and self.last_word_idx >= first_word_before:
            existing = self.rows[self.last_word_idx][COL_ENDTEXT]
            # Combine closing quote (if any in endQ) with </span>
            endQ = self.rows[self.last_word_idx][COL_ENDQ]
            if endQ:
                # Move endQ into end_text, combined with </span>
                self.rows[self.last_word_idx][COL_ENDTEXT] = endQ + existing + '</span>'
                self.rows[self.last_word_idx][COL_ENDQ] = ""
            else:
                self.rows[self.last_word_idx][COL_ENDTEXT] = existing + '</span>'

    # ----- utility -----

    @staticmethod
    def _content_has_verse(content):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "verse":
                return True
        return False

    @staticmethod
    def _first_char_is_wj(content):
        for item in content:
            if isinstance(item, str):
                continue
            if isinstance(item, dict):
                t = item.get("type", "")
                m = item.get("marker", "")
                if t == "verse":
                    continue
                if t == "char" and m == "wj":
                    return True
                return False
        return False


# ---------------------------------------------------------------------------
# File ordering
# ---------------------------------------------------------------------------

def get_usj_files(usj_dir):
    """Get USJ files sorted by canonical Bible order."""
    files = glob(os.path.join(usj_dir, "*.usj"))

    def sort_key(path):
        basename = os.path.basename(path)
        # The prefix is always exactly 2 digits (01-67)
        return int(basename[:2]) if basename[:2].isdigit() else 999

    return sorted(files, key=sort_key)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Convert USJ Bible files (strongs_full) to TSV")
    parser.add_argument("usj_dir",
        help="Directory containing .usj files")
    parser.add_argument("-o", "--output", default="-",
        help="Output TSV file (default: stdout)")
    args = parser.parse_args()

    proc = USJProcessor()

    files = get_usj_files(args.usj_dir)
    if not files:
        print(f"No .usj files found in {args.usj_dir}", file=sys.stderr)
        sys.exit(1)

    print(f"Processing {len(files)} USJ files...", file=sys.stderr)
    for fpath in files:
        print(f"  {os.path.basename(fpath)}", file=sys.stderr)
        proc.process_file(fpath)

    print(f"Total word rows: {len(proc.rows)}", file=sys.stderr)

    # Write output
    if args.output == "-":
        out = sys.stdout
    else:
        out = open(args.output, "w", encoding="utf-8", newline="")

    writer = csv.writer(out, delimiter="\t")
    writer.writerow(HEADER)
    for row in proc.rows:
        writer.writerow(row)

    if args.output != "-":
        out.close()
        print(f"Written to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
