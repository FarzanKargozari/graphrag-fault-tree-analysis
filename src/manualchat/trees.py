"""Build fault trees from the structure of the manuals: a fault, its causes, and the steps for each cause.

Two layouts are understood: guides that give each fault a code and one page per cause, and
troubleshooting tables. Nothing here is written by a language model, so every node has a source page.
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict
from dataclasses import dataclass, field

import pymupdf

from .reader import document_name, page_lines, slanted

CODE = re.compile(r"\b(0*[0-9A-F]{4})(?=\b|[A-Z][a-z])")
STEP = re.compile(r"^\(?(\d{1,2})[.)]?\s+(?=\S)")
FAULT_HEAD = re.compile(r"fault|problem|alarm|failure|symptom|trouble", re.I)
CAUSE_HEAD = re.compile(r"cause|reason", re.I)
FIX_HEAD = re.compile(r"treatment|action|measure|remedy|solution|correct", re.I)
LABEL = re.compile(r"(?:fault|alarm|error) ?(?:#|code\b|no\.|number\b)", re.I)
OFTEN = 0.1             # a line on more than this share of the pages belongs to the layout: a menu, a button, a page header


@dataclass
class Node:
    title: str
    page: int
    children: list["Node"] = field(default_factory=list)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass
class Tree:
    document: str
    code: str
    root: Node

    @property
    def title(self):
        return f"{self.code} {self.root.title}".strip()

    @property
    def pages(self):
        return sorted({n.page for n in self.root.walk()})


def clean(text):
    return re.sub(r"\s+", " ", text or "").strip(" -•o\uf0b7")


# Guides with a coded fault on each page

def code_and_title(lines, layout):
    """The fault code and title from the header of a page, or None. `lines` are (text, size, box)."""
    label = next((r for t, _, r in lines if LABEL.match(t)), None)
    if label is None:
        return None
    header = [(t, r) for t, _, r in lines if r.y0 < label.y1 + 45 and r.x0 > label.x0 - 40 and not LABEL.fullmatch(t) and t not in layout]
    for text, _ in header:
        found = CODE.search(text)
        if found:
            rest = [t if t != text else (t[:found.start()] + " " + t[found.end():]) for t, _ in header]
            title = clean(" ".join(r for r in rest if clean(r)))
            return found.group(1)[-4:], title
    return None


def paragraphs(lines, top, layout):
    """Join lines of one text block below the header. Returns (text, size) in reading order."""
    out = []
    for text, size, box in lines:
        if box.y0 < top or text in layout:
            continue
        if out and not STEP.match(text) and abs(box.x0 - out[-1][2].x0) < 60 and 0 <= box.y0 - out[-1][2].y1 < 0.45 * size \
                and abs(size - out[-1][1]) < 1:
            out[-1] = (out[-1][0] + " " + text, size, out[-1][2] | box)
        else:
            out.append((text, size, box))
    return [(clean(t), s) for t, s, _ in out if len(clean(t)) > 3]


def coded_trees(path):
    """One tree per fault code: the first page is the fault, each later page of the code is a cause."""
    name, pages = document_name(path), OrderedDict()
    with pymupdf.open(path) as pdf:
        texts = [page_lines(page) for page in pdf]
        seen = Counter(text for lines in texts for text in {t for t, _, _ in lines})
        layout = {text for text, n in seen.items() if n > max(3, OFTEN * len(pdf))}
        for number, lines in enumerate(texts, 1):
            found = code_and_title(lines, layout)
            if found:
                top = next(r.y1 for t, _, r in lines if LABEL.match(t)) + 20
                pages.setdefault(found[0], []).append((number, found[1], paragraphs(lines, top, layout)))
    trees = []
    for code, group in pages.items():
        first, title, body = group[0]
        root = Node(title, first)
        for number, _, parts in group[1:]:
            parts = [p for p in parts if p[0].lower() not in title.lower()]
            if not parts:
                continue
            biggest = max(size for _, size in parts[:4])
            cause = next(t for t, size in parts[:4] if size == biggest)
            steps = [STEP.sub("", t) for t, _ in parts if t != cause and len(t.split()) > 4]
            root.children.append(Node(cause, number, [Node(s, number) for s in dict.fromkeys(steps)][:12]))
        if not root.children:      # a fault explained on a single page
            root.children = [Node(t, first) for t, _ in body if len(t.split()) > 4][:12]
        if root.children:
            trees.append(Tree(name, code, root))
    return trees


# Troubleshooting tables

def numbered_items(cell):
    """Split '1. Loose cable 2. Burnt fuse' into {1: 'Loose cable', 2: 'Burnt fuse'}."""
    text = "\n".join(x.strip() for x in (cell or "").splitlines() if x.strip())
    parts = re.split(r"(?:^|\n)\s*(\d{1,2})[.)]\s+", text)
    if len(parts) < 3:
        return {1: clean(text)} if clean(text) else {}
    items = {int(n): clean(t) for n, t in zip(parts[1::2], parts[2::2])}
    return ({0: clean(parts[0])} | items) if clean(parts[0]) else items


def heads_of(cells):
    """Which column holds the fault, the cause and the action, or None if this is not such a table header."""
    if max(map(len, cells)) > 60:
        return None
    heads = {k: next((i for i, c in enumerate(cells) if c and p.search(c)), None)
             for k, p in (("fault", FAULT_HEAD), ("cause", CAUSE_HEAD), ("fix", FIX_HEAD))}
    return heads if heads["fault"] is not None and (heads["cause"] is not None or heads["fix"] is not None) else None


def ruled_tables(page):
    """Rows of each table with lines around its cells. Empty spacer columns are left out."""
    mark = {c for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) if slanted(ln) for s in ln["spans"] for c in s["text"]}
    for table in page.find_tables():
        rows = [[clean_cell(c, mark) for c in row] for row in table.extract()]
        rows = [r for r in rows if any(r)]
        if rows:
            places = [i for i, c in enumerate(rows[0]) if c]
            slim = []
            for row in rows:
                out = [""] * len(places)
                for i, cell in enumerate(row):
                    if cell:
                        k = min(range(len(places)), key=lambda k: abs(places[k] - i))
                        out[k] = f"{out[k]}\n{cell}".strip()
                slim.append(out)
            yield slim


def open_table(page):
    """Rows of a table without lines: columns start under the header words, and rows are split by white space."""
    lines = [(re.sub(r"\s+", " ", "".join(s["text"] for s in ln["spans"])).strip(), pymupdf.Rect(ln["bbox"]))
             for b in page.get_text("dict")["blocks"] for ln in b.get("lines", [])]
    lines = sorted((x for x in lines if x[0] and x[1].y1 < 0.9 * page.rect.height), key=lambda x: (round(x[1].y0), x[1].x0))
    for _, box in lines:
        header = sorted((x for x in lines if abs(x[1].y0 - box.y0) < 3), key=lambda x: x[1].x0)
        names = [t for t, _ in header]
        if 2 <= len(header) <= 4 and max(map(len, names)) < 35 and heads_of(names):
            break
    else:
        return []
    starts, rows, bottom = [r.x0 for _, r in header], [names], None
    for text, r in (x for x in lines if x[1].y0 > header[0][1].y1):
        if bottom is None or r.y0 - bottom > 0.45 * r.height:
            rows.append([""] * len(starts))
        k = max((i for i, x in enumerate(starts) if r.x0 >= x - 8), default=0)
        rows[-1][k] = f"{rows[-1][k]}\n{text}".strip()
        bottom = max(bottom or 0, r.y1)
    return rows


def table_trees(path):
    """One tree per row of a table that has a fault column and a cause or action column."""
    name, trees, heads, last = document_name(path), [], None, 0
    with pymupdf.open(path) as pdf:
        for number, page in enumerate(pdf, 1):
            if page.rect.width > page.rect.height or not page.get_text().strip():
                continue
            tables = list(ruled_tables(page))
            if not any(heads_of(t[0]) for t in tables):
                borderless = open_table(page)
                tables += [borderless] if borderless else []
            for rows in tables:
                found = heads_of(rows[0])
                if found:
                    heads, width, rows = found, len(rows[0]), rows[1:]
                elif not heads or len(rows[0]) != width or number - last > 1:
                    continue           # not a troubleshooting table, nor the next page of one
                last = number
                for row in rows:
                    add_row(trees, name, number, row, heads)
    return [t for t in trees if t.root.children]


def clean_cell(cell, mark=()):
    """The lines of a cell, without the loose letters of a watermark that runs across the table."""
    lines = [re.sub(r"[ \t]+", " ", y).strip() for y in (cell or "").splitlines()]
    if mark:
        loose = "[" + re.escape("".join(sorted(c for c in mark if c.isalpha()))) + "]"
        lines = [re.sub(rf"(?:^|\s){loose}$", "", x) for x in lines]
    return "\n".join(x for x in lines if x)


def add_row(trees, name, number, row, heads):
    def pick(key):
        return row[heads[key]] if heads[key] is not None else ""

    title = re.sub(r"\s*\((?:cont(?:inued|'?d)?)\.?\)", "", clean(pick("fault")), flags=re.I)
    if trees and title == trees[-1].root.title:
        title = ""                     # the same fault goes on, under its name again
    causes = numbered_items(pick("cause") if heads["cause"] is not None else pick("fix"))
    fixes = numbered_items(pick("fix")) if None not in (heads["cause"], heads["fix"]) and heads["fix"] != heads["cause"] else {}
    if title:
        root = Node(title, number)
        trees.append(Tree(name, "", root))
        known = {}
    elif trees:                        # the row continues from the page before
        root = trees[-1].root
        known = dict(enumerate(root.children, 1))
        if 0 in causes and root.children:
            root.children[-1].title += " " + causes.pop(0)
        done = [c.children[-1] for c in root.children if c.children]
        if 0 in fixes and done:
            done[-1].title += " " + fixes.pop(0)
    else:
        return
    for key, text in causes.items():
        known[key] = Node(text, number)
        root.children.append(known[key])
    for key, text in fixes.items():
        home = known.get(key) or (root.children[-1] if root.children else root)
        home.children.append(Node(text, number))


def build(path):
    return coded_trees(path) or table_trees(path)
