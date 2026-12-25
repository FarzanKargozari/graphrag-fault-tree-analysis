"""Read PDF manuals into pages, headings and figures. Scanned pages go through Tesseract."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pymupdf

MIN_WORDS = 15          # a page with fewer words than this, and a picture, is treated as a scan
SCANNED_FIGURE = re.compile(r"\bfig(?:ure)?\b|diagram|drawing|dimensions|chart|\bplan\b|\bview\b|mechanism|panel", re.I)
CAPTION = re.compile(r"^(?:fig(?:ure)?|picture|table)\b[\s.]*[\w(]", re.I)
NUMBERED = re.compile(r"^(?:chapter|section)\s+\d+|^\d+(?:[.-]\d+){0,3}\.?\s+[A-Z]", re.I)


@dataclass
class Page:
    document: str
    number: int
    text: str
    heading: str
    scanned: bool = False
    pictures: str = ""         # words inside the pictures of the page, such as a screen of the machine


@dataclass
class Figure:
    document: str
    page: int
    file: str
    caption: str
    text: str
    description: str = ""      # written by a vision model, when the index is built with --describe


def document_name(path):
    """A readable title from a file name: '06 Pump Guide (1) copy.pdf' becomes '06 Pump Guide'."""
    name = re.sub(r"\.pptx?|\bcopy\b|\(\d+\)", " ", Path(path).stem)
    return re.sub(r"[\s_]+", " ", name).strip()


def short_name(document):
    """The name for the screen, without the number, revision, date and language: '06 Pump Guide Rev 2 03.24 en' becomes 'Pump Guide'."""
    return re.sub(r"^\d+ (?=\D)|( [Rr][Ee][Vv]\.? ?\d+| \d\d\.\d\d| [a-z]{2})+$", "", document) or document


def ocr(pages, dpi=200):
    """Recognise the text of scanned pages, several at a time. `pages` maps page numbers to pages."""
    if pages and not shutil.which("tesseract"):
        raise RuntimeError("This manual has scanned pages. Install Tesseract first (macOS: brew install tesseract).")

    def recognise(image):
        done = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "3"], input=image, capture_output=True, check=True,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        return done.stdout.decode("utf-8", "ignore")

    images = [p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).tobytes("png") for p in pages.values()]
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        return dict(zip(pages, pool.map(recognise, images)))


def ocr_pictures(pdf, repeated, wanted):
    """The words inside the pictures of each page. Screens in a manual are often pictures, so their words are not in its text."""
    if not shutil.which("tesseract"):
        return {}

    def recognise(image):
        done = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"], input=image, capture_output=True,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        lines = {}
        for row in done.stdout.decode("utf-8", "ignore").splitlines()[1:]:
            cells = row.split("\t")
            if len(cells) == 12 and float(cells[10]) >= 60 and re.search(r"\w", cells[11]):     # column 10: how sure Tesseract is
                lines.setdefault(tuple(cells[2:5]), []).append(cells[11])
        return [" ".join(words) for words in lines.values()]

    jobs = []
    for number, page in enumerate(pdf, 1):
        for box in dict.fromkeys(tuple(map(round, i["bbox"])) for i in page.get_image_info()) if number in wanted else ():
            area = pymupdf.Rect(box) & page.rect
            if box not in repeated and abs(area) > 0.01 * abs(page.rect) and min(area.width, area.height) > 40:
                zoom = min(4.2, 2400 / max(area.width, area.height))
                jobs.append((number, page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=area, colorspace=pymupdf.csGRAY).tobytes("png")))
    words = {}
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for (number, _), lines in zip(jobs, pool.map(recognise, [image for _, image in jobs])):
            words.setdefault(number, []).extend(x for x in lines if re.search(r"[A-Za-z]{3}|\d", x))
    return {number: ", ".join(dict.fromkeys(lines)) for number, lines in words.items() if lines}


def tidy(lines):
    return [line for line in (re.sub(r"\s+", " ", x).strip() for x in lines) if len(re.findall(r"\w", line)) > 1]


def slanted(line):
    """Text that is neither horizontal nor vertical is a watermark."""
    return min(map(abs, line["dir"])) > 0.05


def page_lines(page):
    """Text lines from top to bottom, with their font size and position."""
    lines = []
    for block in page.get_text("dict", sort=True)["blocks"]:
        for line in block.get("lines", []):
            if slanted(line):
                continue
            text = re.sub(r"\s+", " ", "".join(s["text"] for s in line["spans"])).strip()
            if text:
                lines.append((text, max(s["size"] for s in line["spans"]), pymupdf.Rect(line["bbox"])))
    return lines


def by_rows(page, lines):
    """The lines of a page with each ruled table written row by row: 'Size: 2.5 | Thread: M5 | Torque: 5.5 Nm'.

    A PDF gives the cells of a table in any order. Without the rows, a number can end up beside the wrong name.
    """
    if page.rect.width > page.rect.height:             # a slide places its boxes freely, they are no table
        return lines
    for table in page.find_tables().tables:
        if table.row_count < 3:
            continue
        def words(cell):
            return " ".join(t for t, _, box in lines if cell and (box.tl + box.br) / 2 in pymupdf.Rect(cell))  # noqa: B023
        rows = [[None if cell is None else words(cell) for cell in row.cells] for row in table.rows]
        heads, last = [], ""
        for cell in rows[0]:                           # a head that spans several columns counts for each of them
            last = last if cell is None else cell
            heads.append(last)
        if sum(bool(h) for h in rows[0]) < 3:
            continue
        written = [" | ".join(f"{h}: {c}" if h and h != c else c for h, c in zip(heads, row) if c) for row in rows[1:]]
        area = pymupdf.Rect(table.bbox)
        inside = [i for i, (_, _, box) in enumerate(lines) if (box.tl + box.br) / 2 in area]
        if inside:
            size = lines[inside[0]][1]
            new = [(w, size, area) for w in written if w]
            lines = lines[:inside[0]] + new + [x for i, x in enumerate(lines) if i > inside[0] and i not in inside]
    return lines


def is_contents(text):
    return len(re.findall(r"\.{5,}", text)) >= 5 or bool(re.search(r"^(table of )?contents\b", text, re.I | re.M)
                                                       and len(re.findall(r"\d+$", text, re.M)) > 8)


def figure_boxes(page, repeated):
    """Boxes of pictures and drawings on a page, joined where they touch, without logos and backgrounds."""
    boxes = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info() if tuple(map(round, i["bbox"])) not in repeated]
    boxes += [pymupdf.Rect(b) for b in page.cluster_drawings()]
    area = abs(page.rect)
    boxes = [b & page.rect for b in boxes if 0.002 * area < abs(b & page.rect) < 0.85 * area]
    joined = True
    while joined:
        joined = False
        for i, a in enumerate(boxes):
            for j in range(i + 1, len(boxes)):
                if (a + (-12, -12, 12, 12)).intersects(boxes[j]):
                    boxes[i] = a | boxes.pop(j)
                    joined = True
                    break
            if joined:
                break
    return [b for b in boxes if abs(b) > 0.03 * area and min(b.width, b.height) > 40]


def caption_for(box, lines, heading):
    """The nearest 'Fig ...' line, or the page heading."""
    near = [(min(abs(r.y0 - box.y1), abs(box.y0 - r.y1)), text) for text, _, r in lines
            if CAPTION.match(text) and r.x1 > box.x0 and r.x0 < box.x1]
    near = [n for n in near if n[0] < 60]
    return min(near)[1] if near else heading


def read(path, figures_dir=None):
    """Return the pages and the figures of one manual. Figure images are saved when figures_dir is given."""
    name, pages, figures = document_name(path), [], []
    with pymupdf.open(path) as pdf:
        layout = [page_lines(page) for page in pdf]
        images = [[tuple(map(round, i["bbox"])) for i in page.get_image_info()] for page in pdf]
        everywhere = Counter()    # lines and pictures that repeat on many pages carry no information
        for lines, boxes in zip(layout, images):
            everywhere.update({t for t, _, _ in lines})
            everywhere.update(set(boxes))
        limit = max(3, 0.3 * len(pdf))
        repeated = {k for k, n in everywhere.items() if n > limit}
        slug = re.sub(r"\W+", "-", name.lower()).strip("-")
        scans = ocr({n: page for n, page in enumerate(pdf, 1) if sum(len(t.split()) for t, _, _ in layout[n - 1]
                                                                    if t not in repeated) < MIN_WORDS
                     and any(abs(pymupdf.Rect(b)) > 0.5 * abs(page.rect) for b in images[n - 1])})
        shown = ocr_pictures(pdf, repeated, set(range(1, len(pdf) + 1)) - set(scans))
        heading = ""
        for number, page in enumerate(pdf, 1):
            lines = [x for x in layout[number - 1] if x[0] not in repeated]
            text = "\n".join(tidy(x[0] for x in by_rows(page, lines)))
            scanned = number in scans
            if scanned:
                text, lines = "\n".join(tidy(scans[number].splitlines())), []
            if is_contents(text):
                continue
            heading = find_heading(text, lines) or heading
            pages.append(Page(name, number, text, heading, scanned, shown.get(number, "")))
            if figures_dir is None:
                continue
            slide = page.rect.width > page.rect.height
            if scanned or slide:   # the page is the figure: a slide, or a scan that mentions one
                useful = SCANNED_FIGURE.search(text) if scanned else any(
                    b not in repeated and abs(pymupdf.Rect(b)) > 0.01 * abs(page.rect) for b in images[number - 1])
                boxes = [page.rect] if useful else []
            else:
                boxes = figure_boxes(page, repeated)
            for count, box in enumerate(boxes, 1):
                file = f"{slug}-p{number:03d}-{count}.jpg"
                clip = (box + (-6, -6, 6, 6)) & page.rect
                Path(figures_dir).mkdir(parents=True, exist_ok=True)
                page.get_pixmap(dpi=90 if slide else 130, clip=clip).save(Path(figures_dir) / file, jpg_quality=80)
                inside = " ".join(t for t, _, r in lines if r.intersects(clip)) or text
                scan_caption = next((x for x in text.splitlines() if CAPTION.match(x)), heading)
                figures.append(Figure(name, number, file, scan_caption if scanned else caption_for(box, lines, heading), inside))
    return pages, figures


def find_heading(text, lines):
    """The most prominent numbered or large line near the top of the page."""
    if lines:
        body = Counter(round(size) for t, size, _ in lines for _ in t.split()).most_common(1)[0][0]
        big = [t for t, size, _ in lines[:12] if size > body + 1.5 and len(t) < 110 and re.search(r"[A-Za-z]{3}", t)]
        numbered = [t for t, _, _ in lines[:12] if NUMBERED.match(t) and len(t) < 90]
        chosen = big[:2] or numbered[:1]
        return " / ".join(dict.fromkeys(chosen))
    top = [t for t in text.splitlines()[:10] if NUMBERED.match(t) and len(t) < 90]
    return " / ".join(dict.fromkeys(top[:2]))
