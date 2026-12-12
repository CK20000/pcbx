r"""
tools/make_report_pdf.py - REPORT.pdf FROM REPORT.md, by one command (BUILDER-B, task B-379; the owner's order of
2026-12-06 20:38: "also produce REPORT.pdf: the final report with the plots ... and before/after board images of the
key boards, each with a caption").

    .venv\Scripts\python.exe tools\make_report_pdf.py [--source REPORT.md] [--out REPORT.pdf] [--base DIR] [--no-check]
    .venv\Scripts\python.exe tools\make_report_pdf.py --selftest [--work DIR]

WHAT IT DOES. It reads the Markdown file and sets THE SAME WORDS IN THE SAME ORDER as a PDF: nothing is left out and
nothing is added but a foot line on every page (the file's name, its first heading, the page number) and the PDF's
outline of the headings. The text of the PDF is text - it can be searched and copied; only the pictures are pictures.

WHAT IT USES. reportlab (the PDF) and pypdf (reading the PDF back) from vendor/report_pdf/site of the project, put
first on sys.path by this file; pillow is the environment's. Nothing is installed, no window is opened and no other
program is started. Fonts: the four Vera files reportlab brings (text) and the PDF's own Courier (code) - the report
is plain ASCII. THE MARKDOWN IS READ BY THIS FILE's OWN READER (no Markdown library is used or needed): the report is
written in GitHub's dialect - a list straight under its lead-in line, a list item's own table, paragraph or fenced
block at two spaces - and Python-Markdown makes run-on paragraphs of those (measured on the report of 2026-12-06:
139 of its 177 list items and 3 of its 4 code blocks found). The folder vendor/report_pdf/site is found FROM THIS
FILE's OWN PLACE: the first folder above it that holds vendor/report_pdf/site is the project.

WHAT OF MARKDOWN IT CARRIES (what REPORT.md has): headings `#` to `####` (deeper ones are set as the fourth level),
paragraphs with **bold**, *italic* and `code`, bullet lists with hanging lines, with blocks of their own (paragraphs,
tables, fenced code - indented to the item's text) and with further levels, numbered lists (the numbers as written),
pipe tables (cells wrapped; the head row repeated on every page; a row goes to the next page whole, and only a row
taller than a page is split), fenced code
(monospaced, long lines wrapped), horizontal rules, HTML comments (left out), block quotes, and pictures:

    ![Figure 7 - the alt text](report_images/x.png)

    *Figure 7 - the caption, one line in italics.*

A line that holds a picture alone is set as the picture, scaled to the text's width (and never taller than a page
holds with its caption); the italic paragraph straight under it is its caption and stays on the same page - the alt
text is then NOT printed (it repeats the caption's head); where no italic paragraph follows, the alt text is the
caption. The picture's path is relative to --base (default: the folder of the source file).

ONE READING THAT IS THE TOOL's OWN: a line that begins with `- ` (or `1. `) straight under a line of text starts a list
only where that line ends a sentence or leads in (`:`, `.`, `;`, `!`, `?`); under a line that stops in the middle of a
sentence it is text - a dash that the wrapping put at the line's start. Every such line is named in the print.

WHAT IT PRINTS: pages, headings, tables, pictures, code blocks, list items, seconds, the file's size - and, unless
--no-check, what reading the PDF back found: every heading in order, the outline's entries, the pictures' count, every
block's words in order. EXIT CODE: 0 made (and read back as written); 1 a picture's file is missing, a block could
not be set, or the read-back does not find what was written - each named; 2 the call cannot be used.

--selftest makes a small PDF from a sample that holds every element above (and one picture it draws itself) in
--work (default tmp/report_pdf_selftest of the project) and checks it by reading it back; it also asks for a
picture that is not there and expects exit code 1 with its name.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _project_root() -> Path:
    """The folder that holds vendor/report_pdf/site - the project, wherever this file lies in it."""
    for folder in (HERE, *HERE.parents):
        if (folder / "vendor" / "report_pdf" / "site").is_dir():
            return folder
    return HERE.parent


ROOT = _project_root()
SITE = ROOT / "vendor" / "report_pdf" / "site"

# ------------------------------------------------------------------------------------------------- the page
PAGE_MARGIN_MM = (15.0, 14.0, 15.0, 16.0)       # left, top, right, bottom
BODY_SIZE, BODY_LEADING = 9.0, 12.0
HEADING_SIZES = {1: 17.0, 2: 13.5, 3: 11.0, 4: 9.5}
TABLE_SIZES = ((4, 7.4), (6, 6.9), (99, 6.4))   # up to N columns: the font size of the cells
CODE_SIZE = 7.2
CODE_SHARE = 0.94                               # `code` in a line of text: this share of the text's size
BULLET_GAP, NUMBER_GAP = 11.0, 17.0             # the room of a list item's marker, in points
BULLETS = ("\u2022", "\u2013", "\u00b7")        # the marker of a bullet by its level (all three are in Vera)
MAX_PICTURE_PX = 3000                           # a wider picture is set smaller in pixels too (the PDF's size)
SENTENCE_ENDS = (":", ".", ";", "!", "?")

# ------------------------------------------------------------------------------------------------- the reader
FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([^`]*)$")
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
RULE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
BULLET = re.compile(r"^( {0,3})([-*+])( +)(\S.*)$")
ORDERED = re.compile(r"^( {0,3})(\d{1,9})([.)])( +)(\S.*)$")
TABLE_RULE = re.compile(r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
PICTURE = re.compile(r"^!\[([^\]]*)\]\(\s*<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\s*\)$")
CAPTION = re.compile(r"^\*(?!\*)(?=\S)(.+)(?<=\S)(?<!\*)\*$", re.S)
QUOTE = re.compile(r"^ {0,3}> ?(.*)$")
COMMENT = re.compile(r"<!--.*?-->", re.S)


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip(" "))


def _without_comments(text: str) -> str:
    """The text without its HTML comments; fenced blocks and `code` on one line are left as they are. The lines keep
    their numbers: a comment's own line breaks stay."""
    out, buffer, fence = [], [], None

    def flush() -> None:
        if not buffer:
            return
        parts = re.split(r"(`+[^`\n]*`+)", "\n".join(buffer))
        for number in range(0, len(parts), 2):
            parts[number] = COMMENT.sub(lambda match: "\n" * match.group(0).count("\n"), parts[number])
        out.extend("".join(parts).split("\n"))
        del buffer[:]

    for line in text.split("\n"):
        if fence is None:
            mark = FENCE.match(line)
            held = "\n".join(buffer)
            if mark and held.rfind("<!--") <= held.rfind("-->"):
                flush()
                fence = (mark.group(2)[0], len(mark.group(2)))
                out.append(line)
            else:
                buffer.append(line)
        else:
            out.append(line)
            closing = line.strip()
            if closing and set(closing) == {fence[0]} and len(closing) >= fence[1]:
                fence = None
    flush()
    return "\n".join(out)


def split_row(line: str) -> list:
    """The cells of one table row: split at `|`, not inside `code`, not at an escaped pipe."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells, current, in_code, position = [], [], False, 0
    while position < len(text):
        char = text[position]
        if char == "`":
            in_code = not in_code
            current.append(char)
        elif char == "\\" and text[position + 1:position + 2] == "|":
            current.append("|")
            position += 1
        elif char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        position += 1
    cells.append("".join(current).strip())
    if in_code:                                              # an odd backtick in the row: split at every pipe
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", text)]
    return cells


class Reader:
    """Markdown text -> a list of blocks (dicts with "kind" and "line"). `notes`: what a reader should know."""

    def __init__(self) -> None:
        self.notes = []

    def read(self, text: str) -> list:
        text = _without_comments(text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4))
        return self._blocks([(number, line) for number, line in enumerate(text.split("\n"), start=1)], inside=False)

    # ---- helpers
    def _starts_table(self, lines: list, position: int) -> bool:
        if position + 1 >= len(lines) or "|" not in lines[position][1]:
            return False
        rule = lines[position + 1][1]
        return bool(TABLE_RULE.match(rule)) and "-" in rule and ("|" in rule or len(split_row(lines[position][1])) == 1)

    def _starts_block(self, lines: list, position: int) -> bool:
        text = lines[position][1]
        return bool(FENCE.match(text) or HEADING.match(text) or RULE.match(text) or self._starts_table(lines, position))

    def _may_break_in(self, before: str, line: tuple, number_one: bool) -> bool:
        """May the list item `line` start a list straight under the text line `before`?"""
        ends = before.rstrip().rstrip("*_`'\")] ")
        yes = ends.endswith(SENTENCE_ENDS) and number_one
        if not yes:
            self.notes.append(f"line {line[0]}: begins with a list marker straight under a line of text that stops in the "
                              f"middle of a sentence - set as TEXT (a Markdown viewer shows a bullet there)")
        return yes

    # ---- blocks
    def _blocks(self, lines: list, inside: bool) -> list:
        blocks, position = [], 0
        while position < len(lines):
            number, text = lines[position]
            if not text.strip():
                position += 1
                continue
            fence = FENCE.match(text)
            if fence:
                position = self._code(lines, position, fence, blocks)
                continue
            heading = HEADING.match(text)
            if heading:
                blocks.append({"kind": "heading", "level": len(heading.group(1)), "text": (heading.group(2) or "").strip(),
                               "line": number})
                position += 1
                continue
            if RULE.match(text):
                blocks.append({"kind": "rule", "line": number})
                position += 1
                continue
            if self._starts_table(lines, position):
                position = self._table(lines, position, blocks)
                continue
            if BULLET.match(text) or ORDERED.match(text):
                position = self._list(lines, position, blocks)
                continue
            if QUOTE.match(text) and text.lstrip().startswith(">"):
                position = self._quote(lines, position, blocks)
                continue
            position = self._paragraph(lines, position, blocks)
        return self._pictures(blocks)

    def _code(self, lines: list, position: int, fence, blocks: list) -> int:
        number = lines[position][0]
        margin, mark = len(fence.group(1)), fence.group(2)
        body, position = [], position + 1
        while position < len(lines):
            text = lines[position][1]
            closing = text.strip()
            if closing.startswith(mark[0] * 3) and not closing.strip(mark[0]) and len(closing) >= len(mark):
                position += 1
                break
            body.append(text[min(margin, _indent(text)):])
            position += 1
        blocks.append({"kind": "code", "text": "\n".join(body), "info": fence.group(3).strip(), "line": number})
        return position

    def _table(self, lines: list, position: int, blocks: list) -> int:
        number = lines[position][0]
        head = split_row(lines[position][1])
        align = []
        for cell in split_row(lines[position + 1][1]):
            cell = cell.strip()
            align.append("CENTER" if cell.startswith(":") and cell.endswith(":") else "RIGHT" if cell.endswith(":") else "LEFT")
        rows, position = [], position + 2
        while position < len(lines):
            text = lines[position][1]
            if not text.strip() or "|" not in text or FENCE.match(text) or HEADING.match(text):
                break
            rows.append(split_row(text))
            position += 1
        width = max([len(head)] + [len(row) for row in rows])
        if any(len(row) > len(head) for row in rows):
            self.notes.append(f"line {number}: a row of this table has more cells than its head - the head is widened")

        def fitted(cells: list) -> list:
            return list(cells) + [""] * (width - len(cells))

        blocks.append({"kind": "table", "head": fitted(head), "rows": [fitted(row) for row in rows],
                       "align": (align + ["LEFT"] * width)[:width], "line": number})
        return position

    def _list(self, lines: list, position: int, blocks: list) -> int:
        number = lines[position][0]
        first = BULLET.match(lines[position][1]) or ORDERED.match(lines[position][1])
        ordered = bool(ORDERED.match(lines[position][1]))
        items = []
        while position < len(lines):
            text = lines[position][1]
            mark = ORDERED.match(text) if ordered else BULLET.match(text)
            if not mark or RULE.match(text):
                break
            if ordered:
                marker, gap, rest = mark.group(2) + mark.group(3), mark.group(4), mark.group(5)
            else:
                marker, gap, rest = mark.group(2), mark.group(3), mark.group(4)
            margin = len(mark.group(1))
            content = margin + len(marker) + (len(gap) if len(gap) <= 4 else 1)
            item = [(lines[position][0], rest)]
            position += 1
            while position < len(lines):
                line_number, text = lines[position]
                if not text.strip():
                    ahead = position + 1
                    while ahead < len(lines) and not lines[ahead][1].strip():
                        ahead += 1
                    if ahead < len(lines) and _indent(lines[ahead][1]) >= content:
                        item.extend((lines[blank][0], "") for blank in range(position, ahead))
                        position = ahead
                        continue
                    break
                if _indent(text) >= content:
                    item.append((line_number, text[content:]))
                    position += 1
                    continue
                if BULLET.match(text) or ORDERED.match(text) or self._starts_block(lines, position):
                    break                                    # the next item, another list or another block
                if item[-1][1].strip():                      # a lazy line: it goes on with the paragraph above it
                    item.append((line_number, text.strip()))
                    position += 1
                    continue
                break
            items.append({"marker": marker, "blocks": self._blocks(item, inside=True), "line": item[0][0]})
            ahead = position
            while ahead < len(lines) and not lines[ahead][1].strip():
                ahead += 1
            if ahead < len(lines) and ahead > position:
                again = ORDERED.match(lines[ahead][1]) if ordered else BULLET.match(lines[ahead][1])
                if again and not RULE.match(lines[ahead][1]):
                    position = ahead                         # a loose list: an empty line between two items
        blocks.append({"kind": "list", "ordered": ordered, "items": items, "line": number})
        return position

    def _quote(self, lines: list, position: int, blocks: list) -> int:
        number, inner = lines[position][0], []
        while position < len(lines):
            mark = QUOTE.match(lines[position][1])
            if not lines[position][1].strip() or not (mark and lines[position][1].lstrip().startswith(">")):
                break
            inner.append((lines[position][0], mark.group(1)))
            position += 1
        blocks.append({"kind": "quote", "blocks": self._blocks(inner, inside=True), "line": number})
        return position

    def _paragraph(self, lines: list, position: int, blocks: list) -> int:
        number = lines[position][0]
        taken = [lines[position][1].strip()]
        raw = [lines[position][1]]
        position += 1
        while position < len(lines):
            text = lines[position][1]
            if not text.strip():
                break
            under = SETEXT.match(text)
            if under and (under.group(1).startswith("=") or len(under.group(1)) >= 2):   # a heading by its underline
                blocks.append({"kind": "heading", "level": 1 if under.group(1).startswith("=") else 2,
                               "text": " ".join(taken), "line": number})
                return position + 1
            if self._starts_block(lines, position) or (QUOTE.match(text) and text.lstrip().startswith(">")):
                break
            bullet, ordered = BULLET.match(text), ORDERED.match(text)
            if bullet or ordered:
                if self._may_break_in(raw[-1], lines[position], number_one=(not ordered) or ordered.group(2) == "1"):
                    break
            taken.append(text.strip())
            raw.append(text)
            position += 1
        hard = []
        for index, line in enumerate(raw):                   # a hard line break: two spaces or a backslash at the line's end
            piece = taken[index]
            if index < len(raw) - 1 and (line.endswith("  ") or line.rstrip().endswith("\\")):
                piece = piece[:-1].rstrip() if piece.endswith("\\") else piece
                hard.append(piece + "\x00")
            else:
                hard.append(piece)
        blocks.append({"kind": "paragraph", "text": " ".join(hard).replace("\x00 ", "\x00"), "line": number})
        return position

    def _pictures(self, blocks: list) -> list:
        """A paragraph that is one picture becomes a picture block; an italic paragraph under it is its caption."""
        out, index = [], 0
        while index < len(blocks):
            block = blocks[index]
            picture = PICTURE.match(block["text"].strip()) if block["kind"] == "paragraph" else None
            if picture:
                made = {"kind": "picture", "alt": picture.group(1).strip(), "path": picture.group(2), "caption": None,
                        "line": block["line"]}
                under = blocks[index + 1] if index + 1 < len(blocks) else None
                if under and under["kind"] == "paragraph" and CAPTION.match(under["text"].strip()):
                    made["caption"] = under["text"].strip()
                    index += 1
                out.append(made)
            else:
                out.append(block)
            index += 1
        return out


# ------------------------------------------------------------------------------------------------- the line's markup
def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _code_spans(text: str) -> tuple:
    """-> (the text with every `code` span replaced by one private character, the spans' contents)."""
    spans, out, position = [], [], 0
    for opening in re.finditer(r"`+", text):
        if opening.start() < position:
            continue
        ticks = opening.group(0)
        closing = re.compile(r"(?<!`)" + re.escape(ticks) + r"(?!`)").search(text, opening.end())
        if not closing:
            continue
        inner = text[opening.end():closing.start()].replace("\x00", " ")
        if inner.startswith(" ") and inner.endswith(" ") and inner.strip():
            inner = inner[1:-1]
        out.append(text[position:opening.start()])
        out.append(chr(0xE000 + len(spans)))
        spans.append(inner)
        position = closing.end()
    out.append(text[position:])
    return "".join(out), spans


BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)", re.S)
ITALIC = re.compile(r"(?<![\*\w])\*(?=[^\s\*])([^<>]+?)(?<=[^\s\*])\*(?![\*\w])", re.S)
LINK = re.compile(r"(?<!!)\[([^\]\[]+)\]\(\s*<?([^)\s>]+)>?(?:\s+&quot;[^)]*&quot;|\s+\"[^\")]*\")?\s*\)")


def _marked(text: str) -> tuple:
    """One paragraph's Markdown -> (its characters, escaped, with <b>, <i>, <a> and <br/> set and every `code` span
    held as one private character; the spans' contents)."""
    held, spans = _code_spans(text)
    held = _escape(held)
    held = BOLD.sub(lambda match: "<b>" + match.group(1) + "</b>", held)
    held = ITALIC.sub(lambda match: "<i>" + match.group(1) + "</i>", held)

    def link(match) -> str:
        words, target = match.group(1), match.group(2)
        if re.match(r"^(https?://|mailto:)", target):
            return f'<a href="{target}" color="#1a4e8a">{words}</a>'
        return f"{words} ({target})"

    held = LINK.sub(link, held)
    return held.replace("\x00", "<br/>"), spans


def markup(text: str, code_size: float) -> str:
    """One paragraph's Markdown -> reportlab's paragraph markup: the same characters, with bold, italic and the code font."""
    held, spans = _marked(text)

    def code(match) -> str:
        inner = _escape(spans[ord(match.group(0)) - 0xE000])
        return f'<font face="Courier" size="{code_size:.2f}" backColor="#f0f0ee">{inner}</font>'

    return re.sub("[\ue000-\uf8ff]", code, held)


def plain(text: str) -> str:
    """One paragraph's Markdown -> the characters a reader sees (what `markup` sets, without its tags)."""
    held, spans = _marked(text)
    held = re.sub(r"</?(?:b|i|a)(?: [^<>]*)?>", "", held.replace("<br/>", " "))
    held = held.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return re.sub("[\ue000-\uf8ff]", lambda match: spans[ord(match.group(0)) - 0xE000], held)


# ------------------------------------------------------------------------------------------------- the PDF
class Problem(Exception):
    """What the tool names and ends with exit code 1 for."""


def _libraries():
    if str(SITE) not in sys.path:
        sys.path.insert(0, str(SITE))
    try:
        import reportlab                                          # noqa: F401
    except ImportError as error:
        raise SystemExit(f"make_report_pdf: reportlab is not in {SITE} ({error}) - see vendor/report_pdf") from error


class Maker:
    """Blocks -> the flowables of one PDF, and the file."""

    def __init__(self, source_name: str, base: Path) -> None:
        _libraries()
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        self.colors, self.mm, self.ParagraphStyle = colors, mm, ParagraphStyle
        self.pdfmetrics = pdfmetrics
        for name, file_name in (("Vera", "Vera.ttf"), ("VeraBd", "VeraBd.ttf"), ("VeraIt", "VeraIt.ttf"), ("VeraBI", "VeraBI.ttf")):
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, file_name))
        pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="VeraBd", italic="VeraIt", boldItalic="VeraBI")
        self.page = A4
        left, top, right, bottom = (value * mm for value in PAGE_MARGIN_MM)
        self.margins = (left, top, right, bottom)
        self.width = A4[0] - left - right
        self.height = A4[1] - top - bottom
        self.source_name, self.base = source_name, base
        self.title = source_name
        self.counts = {"headings": 0, "tables": 0, "table rows": 0, "rows taller than a page": 0, "pictures": 0,
                       "code blocks": 0, "list items": 0, "paragraphs": 0, "rules": 0}
        self.heard = []                                       # (level, the heading's words) as they are set
        self.words = []                                       # (the source line, the words a reader sees) - for the read-back
        self.problems = []
        self.plain_set = []                                   # blocks set without their bold / italic (their markup failed)
        self._styles = {}
        self._outline_level = -1
        self._keys = 0
        self._groups = 0

    # ---- styles
    def style(self, kind: str, indent: float = 0.0, size: float = BODY_SIZE, align: str = "LEFT"):
        key = (kind, round(indent, 2), round(size, 2), align)
        if key in self._styles:
            return self._styles[key]
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
        alignment = {"LEFT": TA_LEFT, "CENTER": TA_CENTER, "RIGHT": TA_RIGHT}[align]
        common = dict(fontName="Vera", fontSize=size, leading=round(size * BODY_LEADING / BODY_SIZE, 2), alignment=alignment,
                      leftIndent=indent, splitLongWords=1, allowWidows=1, allowOrphans=1, textColor=self.colors.black)
        if kind == "body":
            made = self.ParagraphStyle(f"body{len(self._styles)}", spaceAfter=4.5, **common)
        elif kind == "item":
            made = self.ParagraphStyle(f"item{len(self._styles)}", spaceAfter=2.5, **common)
        elif kind in ("cell", "head"):
            common.update(leading=round(size * 1.22, 2), leftIndent=0, fontName="VeraBd" if kind == "head" else "Vera")
            made = self.ParagraphStyle(f"{kind}{len(self._styles)}", **common)
        elif kind == "caption":
            common.update(fontName="VeraIt", fontSize=8.0, leading=10.4, alignment=TA_LEFT)
            made = self.ParagraphStyle(f"caption{len(self._styles)}", spaceBefore=3, spaceAfter=9, **common)
        elif kind == "code":
            made = self.ParagraphStyle(f"code{len(self._styles)}", fontName="Courier", fontSize=CODE_SIZE, leading=CODE_SIZE * 1.25,
                                       leftIndent=indent + 4, backColor=self.colors.HexColor("#f4f4f2"), borderPadding=(3, 3, 3, 3),
                                       spaceBefore=5, spaceAfter=8, textColor=self.colors.black)
        else:                                                 # a heading: "h1" .. "h4"
            level = int(kind[1])
            size = HEADING_SIZES[level]
            made = self.ParagraphStyle(f"{kind}{len(self._styles)}", fontName="VeraBd", fontSize=size, leading=size * 1.25,
                                       spaceBefore={1: 4, 2: 14, 3: 11, 4: 8}[level], spaceAfter={1: 9, 2: 6, 3: 5, 4: 4}[level],
                                       leftIndent=indent, keepWithNext=1, textColor=self.colors.HexColor("#111111"),
                                       splitLongWords=1)
        self._styles[key] = made
        return made

    def group(self) -> int:
        self._groups += 1
        return self._groups

    def paragraph(self, text: str, style, line: int, bullet: str = None, what: str = "paragraph", group: int = None):
        """A Paragraph of the Markdown text; where its markup cannot be set, the same words without bold and italic."""
        from reportlab.platypus import Paragraph
        code_size = style.fontSize * CODE_SHARE
        self.words.append((line, plain(text), group if group is not None else self.group()))
        try:
            return Paragraph(markup(text, code_size), style, bulletText=bullet)
        except Exception as error:                            # never a word lost for a mark that does not close
            self.plain_set.append(f"line {line}: the {what} is set without its bold / italic ({type(error).__name__}: "
                                  f"{str(error)[:80]})")
            return Paragraph(_escape(plain(text)), style, bulletText=bullet)

    # ---- blocks -> flowables
    def flow(self, blocks: list, indent: float = 0.0, level: int = 0) -> list:
        from reportlab.platypus import HRFlowable, Indenter, Preformatted
        out = []
        for block in blocks:
            kind = block["kind"]
            if kind == "heading":
                out.append(self._heading(block, indent))
            elif kind == "paragraph":
                self.counts["paragraphs"] += 1
                out.append(self.paragraph(block["text"], self.style("body", indent), block["line"]))
            elif kind == "rule":
                self.counts["rules"] += 1
                out.append(HRFlowable(width="100%", thickness=0.7, color=self.colors.HexColor("#888888"), spaceBefore=7,
                                      spaceAfter=8))
            elif kind == "code":
                self.counts["code blocks"] += 1
                size = CODE_SIZE
                room = self.width - indent - 4 - 8
                columns = max(20, int(room / (0.6 * size)))
                text = block["text"].replace("\t", "    ")
                self.words.append((block["line"], text, self.group()))
                out.append(Preformatted(text, self.style("code", indent), maxLineLength=columns, splitChars=" ,;/|\\-=:",
                                        newLineChars=""))
            elif kind == "table":
                made = self._table(block, indent)
                if indent:
                    out.extend([Indenter(left=indent), made, Indenter(left=-indent)])
                else:
                    out.append(made)
            elif kind == "picture":
                out.extend(self._picture(block, indent))
            elif kind == "quote":
                out.extend(self.flow(block["blocks"], indent + 14.0, level))
            elif kind == "list":
                out.extend(self._list(block, indent, level))
            else:
                raise Problem(f"line {block.get('line')}: a block of the kind {kind!r} cannot be set")
        return out

    def _heading(self, block: dict, indent: float):
        from reportlab.platypus import Paragraph
        level = min(max(int(block["level"]), 1), 4)
        words = plain(block["text"])
        self.counts["headings"] += 1
        self.heard.append((level, words))
        if self.counts["headings"] == 1:
            self.title = words
        self._keys += 1
        key = f"h{self._keys}"
        outline = min(level - 1, self._outline_level + 1)     # the outline never jumps down two levels at once
        self._outline_level = outline

        class Heading(Paragraph):
            def draw(self) -> None:
                canvas = self.canv
                canvas.bookmarkHorizontal(key, 0, self.height + 6)
                canvas.addOutlineEntry(words[:200], key, level=outline, closed=outline >= 1)
                Paragraph.draw(self)

        self.words.append((block["line"], words, self.group()))
        style = self.style(f"h{level}", indent)
        try:
            return Heading(markup(block["text"], style.fontSize * CODE_SHARE), style)
        except Exception:
            return Heading(_escape(words), style)

    def _list(self, block: dict, indent: float, level: int) -> list:
        out = []
        for item in block["items"]:
            self.counts["list items"] += 1
            if block["ordered"]:
                marker, gap = item["marker"], NUMBER_GAP + 3.2 * max(0, len(item["marker"]) - 2)
            else:
                marker, gap = BULLETS[min(level, len(BULLETS) - 1)], BULLET_GAP
            inner = item["blocks"]
            style = self.style("item", indent + gap)
            bullet_style = self.ParagraphStyle(f"{style.name}b{len(self._styles)}", parent=style, bulletIndent=indent,
                                               bulletFontName="Vera", bulletFontSize=style.fontSize)
            if inner and inner[0]["kind"] == "paragraph":
                self.counts["paragraphs"] += 1
                out.append(self.paragraph(inner[0]["text"], bullet_style, inner[0]["line"], bullet=marker, what="list item"))
                rest = inner[1:]
            else:                                             # an item that begins with a table, a code block or a list
                from reportlab.platypus import Paragraph
                out.append(Paragraph("", bullet_style, bulletText=marker))
                rest = inner
            if rest:
                out.extend(self.flow(rest, indent + gap, level + 1))
        return out

    def _table(self, block: dict, indent: float):
        from reportlab.platypus import Table, TableStyle
        self.counts["tables"] += 1
        self.counts["table rows"] += len(block["rows"])
        columns = len(block["head"])
        size = next(points for limit, points in TABLE_SIZES if columns <= limit)
        room = self.width - indent
        padding = 2.6
        widths = self._column_widths(block, size, room, padding)
        head_group = self.group()
        data = [[self.paragraph(cell, self.style("head", 0, size, block["align"][column]), block["line"], what="table head",
                                group=head_group)
                 for column, cell in enumerate(block["head"])]]
        for row_number, row in enumerate(block["rows"]):
            row_group = self.group()
            data.append([self.paragraph(cell, self.style("cell", 0, size, block["align"][column]), block["line"] + 2 + row_number,
                                        what="table cell", group=row_group)
                         for column, cell in enumerate(row)])
        grey = self.colors.HexColor("#9a9a9a")
        look = TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.35, grey),
            ("BACKGROUND", (0, 0), (-1, 0), self.colors.HexColor("#e9e9e6")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), padding), ("RIGHTPADDING", (0, 0), (-1, -1), padding),
            ("TOPPADDING", (0, 0), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ])
        # a row goes to the next page WHOLE, under the repeated head row. Only where a row is taller than a page holds
        # is the table allowed to split inside a row (reportlab then sets the head row once more in front of that row)
        made = Table(data, colWidths=widths, repeatRows=1, splitByRow=1, splitInRow=0, hAlign="LEFT")
        made.setStyle(look)
        made.wrap(room, self.height)
        heights = list(getattr(made, "_rowHeights", None) or [])
        if len(heights) > 1 and heights[0] + max(heights[1:]) > self.height - 2.0:
            self.counts["rows taller than a page"] += sum(1 for height in heights[1:] if heights[0] + height > self.height - 2.0)
            made = Table(data, colWidths=widths, repeatRows=1, splitByRow=1, splitInRow=1, hAlign="LEFT")
            made.setStyle(look)
        made.spaceBefore, made.spaceAfter = 4, 9
        return made

    def _column_widths(self, block: dict, size: float, room: float, padding: float) -> list:
        """The columns' widths: each at least as wide as its longest word (to a limit), the rest of the room by the
        square root of what the column holds - so that a column of long sentences is wide and no table is taller
        than it must be."""
        measure = self.pdfmetrics.stringWidth
        columns = len(block["head"])
        rows = [block["head"]] + block["rows"]
        least, most, load = [], [], []
        for column in range(columns):
            texts = [plain(row[column]) for row in rows]
            words = [word for text in texts for word in text.split()] or [""]
            longest = max(measure(word, "VeraBd", size) for word in words)
            whole = max(measure(text, "VeraBd", size) for text in texts)
            least.append(min(longest, 0.24 * room) + 2 * padding + 1.5)
            most.append(whole + 2 * padding + 1.5)
            load.append(sum(len(text) for text in texts) + 1)
        if sum(most) <= room:
            return most
        if sum(least) >= room:
            return [room * value / sum(least) for value in least]
        widths = list(least)
        free = [column for column in range(columns) if most[column] > least[column]]
        spare = room - sum(widths)
        while free and spare > 0.01:
            total = sum(load[column] ** 0.5 for column in free)
            capped = [column for column in free if widths[column] + spare * load[column] ** 0.5 / total >= most[column]]
            if not capped:
                for column in free:
                    widths[column] += spare * load[column] ** 0.5 / total
                break
            for column in capped:
                spare -= most[column] - widths[column]
                widths[column] = most[column]
                free.remove(column)
        return widths

    def _picture(self, block: dict, indent: float):
        from PIL import Image as PilImage
        from reportlab.platypus import Image, KeepTogether, Spacer
        path = (self.base / block["path"]).resolve()
        if not path.is_file():
            raise Problem(f"line {block['line']}: the picture {block['path']} is not there ({path})")
        try:
            with PilImage.open(path) as opened:
                pixels = opened.size
        except Exception as error:
            raise Problem(f"line {block['line']}: the picture {block['path']} cannot be read ({type(error).__name__}: {error})")
        self.counts["pictures"] += 1
        caption_text = block["caption"] or ("*" + block["alt"] + "*" if block["alt"] else "")
        caption = self.paragraph(caption_text, self.style("caption", indent), block["line"], what="caption") if caption_text else None
        room = self.width - indent
        under = (caption.wrap(room, self.height)[1] + 14.0) if caption is not None else 4.0
        width = room
        height = width * pixels[1] / pixels[0]
        tallest = self.height - under - 8.0
        if height > tallest:
            height = tallest
            width = height * pixels[0] / pixels[1]
        source = str(path)
        if pixels[0] > MAX_PICTURE_PX:                        # set smaller in pixels too: the file would grow for nothing
            import io
            with PilImage.open(path) as opened:
                smaller = opened.convert("RGB").resize((MAX_PICTURE_PX, round(MAX_PICTURE_PX * pixels[1] / pixels[0])))
            buffer = io.BytesIO()
            smaller.save(buffer, format="PNG")
            buffer.seek(0)
            source = buffer
        picture = Image(source, width=width, height=height, hAlign="LEFT")
        kept = KeepTogether([Spacer(1, 5), picture] + ([caption] if caption is not None else [Spacer(1, 6)]))
        if indent:
            from reportlab.platypus import Indenter
            return [Indenter(left=indent), kept, Indenter(left=-indent)]
        return [kept]

    # ---- the file
    def build(self, story: list, out_path: Path) -> int:
        """Write the PDF. -> its pages."""
        from reportlab import rl_config
        from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate
        from reportlab.platypus.doctemplate import LayoutError
        rl_config.useA85 = 0                                  # pictures as binary streams: a quarter smaller
        left, top, right, bottom = self.margins
        maker = self
        pages = [0]

        def foot(canvas, document) -> None:
            pages[0] = max(pages[0], canvas.getPageNumber())
            canvas.saveState()
            canvas.setFont("Vera", 7)
            canvas.setFillColor(maker.colors.HexColor("#555555"))
            canvas.drawString(left, bottom - 8.5 * maker.mm, maker.foot_words())
            canvas.drawRightString(maker.page[0] - right, bottom - 8.5 * maker.mm, f"page {canvas.getPageNumber()}")
            canvas.setStrokeColor(maker.colors.HexColor("#bbbbbb"))
            canvas.setLineWidth(0.4)
            canvas.line(left, bottom - 5.0 * maker.mm, maker.page[0] - right, bottom - 5.0 * maker.mm)
            canvas.restoreState()

        document = BaseDocTemplate(str(out_path), pagesize=self.page, leftMargin=left, rightMargin=right, topMargin=top,
                                   bottomMargin=bottom, title=self.title, author="pcbx", subject=self.source_name,
                                   creator="tools/make_report_pdf.py", pageCompression=1, allowSplitting=1)
        frame = Frame(left, bottom, self.width, self.height, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
                      id="text")
        document.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=foot)])
        try:
            document.build(story)
        except LayoutError as error:
            raise Problem("a block could not be set: " + " ".join(str(error).split())[:600]) from error
        except Problem:
            raise
        except Exception as error:
            raise Problem(f"a block could not be set ({type(error).__name__}): " + " ".join(str(error).split())[:600]) from error
        return pages[0]

    def foot_words(self) -> str:
        """The foot line's words: the file's name and its first heading - cut where they would reach the page number."""
        words = f"{self.source_name} - {self.title}"
        measure = self.pdfmetrics.stringWidth
        room = self.width - measure("page 99999", "Vera", 7) - 14.0
        if measure(words, "Vera", 7) <= room:
            return words
        while len(words) > 1 and measure(words + "...", "Vera", 7) > room:
            words = words[:-1]
        return words.rstrip() + "..."


# ------------------------------------------------------------------------------------------------- reading it back
def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _pictures_drawn(page) -> int:
    """How often the page's content draws a picture (an image XObject) - counted, nothing is decoded."""
    resources = page.get("/Resources")
    resources = resources.get_object() if resources is not None else {}
    objects = resources.get("/XObject")
    if objects is None:
        return 0
    objects = objects.get_object()
    names = [name for name in objects if objects[name].get_object().get("/Subtype") == "/Image"]
    if not names:
        return 0
    content = page.get_contents()
    data = content.get_data() if content is not None else b""
    return sum(len(re.findall(re.escape(name.encode("latin-1")) + rb"\s+Do\b", data)) for name in names)


WINDOW = 4000        # how far behind the last found block the next one is looked for (squeezed characters)
PIECE = 18           # a block that is not found whole is looked for in pieces of this many characters


def read_back(pdf_path: Path, maker: Maker, pages_made: int) -> list:
    """Read the PDF with pypdf and hold it against what was set. -> the lines of what was found; raises Problem with
    every finding that is not as written."""
    _libraries()
    from pypdf import PdfReader
    reader = PdfReader(str(pdf_path))
    wrong = []
    if len(reader.pages) != pages_made:
        wrong.append(f"the file has {len(reader.pages)} pages where {pages_made} were set")
    foot = _squeezed(maker.foot_words())
    stream, pictures, empty = [], 0, []
    for number, page in enumerate(reader.pages, start=1):
        text = _squeezed(page.extract_text() or "")
        for own in (foot, f"page{number}"):                   # the foot line is the tool's, not the report's
            where = text.find(own)
            if where >= 0:
                text = text[:where] + text[where + len(own):]
        drawn = _pictures_drawn(page)
        if not text and not drawn:
            empty.append(number)
        stream.append(text)
        pictures += drawn
    stream = "".join(stream)
    if empty:
        wrong.append(f"page(s) without a word and without a picture: {empty[:10]}")
    if pictures != maker.counts["pictures"]:
        wrong.append(f"{pictures} pictures are drawn in the file where {maker.counts['pictures']} were set")

    def entries(outline) -> list:
        found = []
        for entry in outline:
            if isinstance(entry, list):
                found.extend(entries(entry))
            else:
                found.append(str(entry.title))
        return found

    outline = entries(reader.outline)
    if [_squeezed(title) for title in outline] != [_squeezed(words[:200]) for _level, words in maker.heard]:
        wrong.append(f"the outline has {len(outline)} entries where {len(maker.heard)} headings were set, or other words")
    cursor, lost_headings = 0, []
    for _level, words in maker.heard:                         # every heading, in order
        where = stream.find(_squeezed(words), cursor)
        if where < 0:
            lost_headings.append(words[:70])
        else:
            cursor = where + len(_squeezed(words))
    if lost_headings:
        wrong.append(f"{len(lost_headings)} heading(s) not found in the text in order: " + " | ".join(lost_headings[:5]))
    # every block's words, in order. The cells of ONE table row are one group: where a row is split over two pages
    # each cell's first part stands before every cell's second part, so each cell is looked for from the row's start
    cursor, whole, parts, lost, slack = 0, 0, 0, [], 0
    position = 0
    while position < len(maker.words):
        group = maker.words[position][2]
        furthest = cursor
        while position < len(maker.words) and maker.words[position][2] == group:
            line, words, _group = maker.words[position]
            position += 1
            wanted = _squeezed(words)
            if not wanted:
                continue
            reach = cursor + WINDOW + slack + len(wanted)
            where = stream.find(wanted, cursor, reach)
            if where >= 0:
                whole += 1
                furthest = max(furthest, where + len(wanted))
                continue
            # not in one piece: follow it through the stream - as far as both agree, then on where its next
            # characters stand again (behind a page break: the foot line is gone, a repeated head row is not)
            at = stream.find(wanted[:PIECE], cursor, reach)
            done, breaks, missing = 0, 0, 0
            while at >= 0 and done < len(wanted):
                run = 0
                limit = min(len(wanted) - done, len(stream) - at)
                while run < limit and stream[at + run] == wanted[done + run]:
                    run += 1
                done += run
                at += run
                if done >= len(wanted):
                    break
                on = stream.find(wanted[done:done + PIECE], at, at + WINDOW)
                if on < 0:
                    missing += 1
                    done += min(PIECE, len(wanted) - done)     # these characters are not found: go on behind them
                    continue
                breaks += 1
                at = on
            if at >= 0 and missing == 0 and breaks <= 2 + len(wanted) // 1500:
                parts += 1
                furthest = max(furthest, at)
            else:
                lost.append(f"line {line}: {words[:60]!r} ({'its first words are not found' if at < 0 else str(missing) + ' piece(s) missing, ' + str(breaks) + ' break(s)'})")
        slack = 0 if furthest > cursor else slack + sum(len(_squeezed(entry[1])) for entry in maker.words if entry[2] == group)
        cursor = furthest
    if lost:
        wrong.append(f"{len(lost)} block(s) whose words are not found in the file's text in order: " + " | ".join(lost[:8]))
    said = [f"read back with pypdf: {len(reader.pages)} pages, each with words or a picture; {len(outline)} outline entries; "
            f"{pictures} pictures drawn; {len(stream)} characters of text without the foot lines; {len(maker.heard)} headings "
            f"found in order; the words of {whole + parts} blocks found in order ({parts} of them in pieces: a page break "
            f"or a repeated table head stands inside them)"]
    if wrong:
        raise Problem("the read-back does not find what was written - " + "; ".join(wrong))
    return said


# ------------------------------------------------------------------------------------------------- the command
def make(source: Path, out_path: Path, base: Path = None, check: bool = True, quiet: bool = False) -> dict:
    """The PDF of one Markdown file. -> what was made (counts, pages, seconds, bytes). Raises Problem."""
    started = time.time()
    text = source.read_text(encoding="utf-8")
    reader = Reader()
    blocks = reader.read(text)
    maker = Maker(source.name, base if base is not None else source.parent)
    story = maker.flow(blocks)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pages = maker.build(story, out_path)
    made = dict(maker.counts, pages=pages, bytes=out_path.stat().st_size, notes=reader.notes + maker.plain_set)
    lines = [f"{out_path}: {pages} pages, {made['bytes']} bytes, from {source} ({len(text)} characters)",
             "set: " + ", ".join(f"{count} {name}" for name, count in maker.counts.items())]
    lines += ["note - " + note for note in made["notes"]]
    if check:
        lines += read_back(out_path, maker, pages)
    made["seconds"] = round(time.time() - started, 1)
    lines.append(f"{made['seconds']} s")
    made["lines"] = lines
    if not quiet:
        print("\n".join(lines))
    return made


SAMPLE = """# The sample of make_report_pdf

A paragraph with **bold words**, *italic words* and `code_with_underscores.py`, wrapped over
two lines of the source. A star that stands alone * stays a star, and so does a_b_c.

<!-- a comment that must not be printed: HIDDENWORD -->

## Lists

The lead-in line of a list ends with a colon:
- the first bullet, with a hanging
  line under it that belongs to it
- the second bullet has blocks of its own:

  | row | what it says |
  |---|---|
  | one | a table inside a list item |

  A paragraph inside the same item.

  ```
  a fenced block inside the item
  ```
- the third bullet has a second level:
  - the second level, first
  - the second level, second, with **bold**
- a bullet whose line stops in the middle
  - 16 s became 434 s - and this dash is text, not a bullet

1. the first numbered item
2. the second numbered item,
   with a hanging line
10. the tenth, as it is written

### Tables

| Row | OFF | ON | Counted | What won |
|:---|---:|---:|:---:|---|
| multichannel_mixer.route | 81.121 (6 open) | 91.913 (0 open) | +10.792 | freerouting's board: 44 vias for 82 |
| a_row_with_a_long_cell | 1 | 2 | 0 | LONGCELL |
| the last row | 3 | 4 | 0 | `tmp/a/very/long/path/that/has/no/space/in/it/and/must/be/broken/somewhere/file_name.json` |

#### The fourth level

##### A fifth level is set as the fourth

```
a line of code
a very long line of code LONGLINE
    an indented line with <angle> & ampersand
```

---

> A quoted paragraph.

![Figure 1 - the alt text that is not printed ALTWORD](sample_picture.png)

*Figure 1 - the caption of the picture, one line in italics (`sample_picture.png`).*

![Figure 2 - the alt text that IS the caption](sample_picture.png)

The last paragraph.
"""


def selftest(work: Path) -> int:
    """A small PDF with every element, read back. -> 0 when everything is as written."""
    _libraries()
    from PIL import Image as PilImage, ImageDraw
    from pypdf import PdfReader
    work.mkdir(parents=True, exist_ok=True)
    picture = PilImage.new("RGB", (1200, 420), (250, 250, 246))
    pen = ImageDraw.Draw(picture)
    for step in range(0, 1200, 60):
        pen.line([(step, 0), (1200 - step, 419)], fill=(30, 90 + step % 120, 160), width=3)
    pen.rectangle([20, 20, 1179, 399], outline=(20, 20, 20), width=4)
    picture.save(work / "sample_picture.png")
    long_cell = " ".join(f"word{number} of a cell that is longer than a page" for number in range(1, 700))
    long_line = "x".join(f"piece{number}" for number in range(1, 60))
    sample = SAMPLE.replace("LONGCELL", long_cell).replace("LONGLINE", long_line)
    source, out_path = work / "sample.md", work / "sample.pdf"
    source.write_text(sample, encoding="utf-8")
    failures = []
    try:
        made = make(source, out_path)
    except Problem as problem:
        print(f"selftest: the sample could not be made - {problem}")
        return 1
    reader = PdfReader(str(out_path))
    text = _squeezed("".join(page.extract_text() or "" for page in reader.pages))
    expected = {"headings": 5, "tables": 2, "pictures": 2, "code blocks": 2, "list items": 9, "rules": 1}
    for name, count in expected.items():
        if made[name] != count:
            failures.append(f"{name}: {made[name]} set where the sample has {count}")
    if made["pages"] < 3 or made["rows taller than a page"] != 1:
        failures.append(f"{made['pages']} pages, {made['rows taller than a page']} row(s) taller than a page - the long cell "
                        f"should be the one such row and run over several pages")
    for words, wanted in (("HIDDENWORD", False), ("ALTWORD", False), ("alttextthatIStheCaption".lower(), True),
                          ("word699ofacellthatislongerthanapage", True), ("piece59", True), ("<angle>&ampersand", True),
                          ("-16sbecame434s-andthisdashistext", True), ("Astarthatstandsalone*staysastar,andsodoesa_b_c.", True),
                          ("10.thetenth", True), ("code_with_underscores.py", True)):
        found = (words in text) or (words in text.lower())
        if found != wanted:
            failures.append(f"{words!r} is {'in' if found else 'not in'} the PDF's text")
    heads = text.count("RowOFFONCountedWhatwon")
    if heads < 2:
        failures.append(f"the head row of the long table stands {heads} time(s) in the text - it is not repeated on the next page")
    if sum(1 for note in made["notes"] if "set as TEXT" in note) != 1:
        failures.append(f"the one dash at a line's start should be named as text, once: {made['notes']}")
    if len(reader.outline) == 0:
        failures.append("the PDF has no outline")
    broken = work / "sample_missing.md"
    broken.write_text(sample.replace("(sample_picture.png)", "(no_such_picture.png)", 1), encoding="utf-8")
    try:
        make(broken, work / "sample_missing.pdf", quiet=True)
        failures.append("a picture that is not there did not stop the tool")
    except Problem as problem:
        if "no_such_picture.png" not in str(problem):
            failures.append(f"the missing picture is not named: {problem}")
    if failures:
        print("selftest: NOT AS WRITTEN")
        for failure in failures:
            print("  - " + failure)
        return 1
    print(f"selftest: OK - {out_path} ({made['pages']} pages) holds every element and reads back as written; a missing "
          f"picture is named and ends the tool")
    return 0


def main(arguments: list = None) -> int:
    parser = argparse.ArgumentParser(description="REPORT.pdf from REPORT.md (reportlab from vendor/report_pdf/site).")
    parser.add_argument("--source", default=None, help="the Markdown file (default: REPORT.md of the project)")
    parser.add_argument("--out", default=None, help="the PDF (default: the source's name with .pdf, beside it)")
    parser.add_argument("--base", default=None, help="the folder the pictures' paths start from (default: the source's folder)")
    parser.add_argument("--no-check", action="store_true", help="do not read the PDF back")
    parser.add_argument("--selftest", action="store_true", help="make and check a small sample PDF")
    parser.add_argument("--work", default=None, help="--selftest: the folder of the sample (default: tmp/report_pdf_selftest)")
    options = parser.parse_args(arguments)
    if options.selftest:
        return selftest(Path(options.work) if options.work else ROOT / "tmp" / "report_pdf_selftest")
    source = Path(options.source) if options.source else ROOT / "REPORT.md"
    if not source.is_file():
        print(f"make_report_pdf: no such file: {source}")
        return 2
    out_path = Path(options.out) if options.out else source.with_suffix(".pdf")
    try:
        make(source, out_path, base=Path(options.base) if options.base else None, check=not options.no_check)
    except Problem as problem:
        print(f"make_report_pdf: NOT MADE AS WRITTEN - {problem}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
