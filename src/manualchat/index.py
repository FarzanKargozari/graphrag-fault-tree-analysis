"""Search over the manuals: BM25, optional embeddings from Ollama, and links between pages, figures and faults."""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .reader import Figure, Page
from .trees import Node, Tree

STOP = set("""a an and are as at be been but by can could do does for from had has have how i if in into is it its me my of on or our
should so than that the their them then there these they this to too was we were what when where which who why will with would you your
s t please tell about much many often""".split())


def tokens(text):
    """Lower-case words with a light stem. Codes such as 'E12' and 'M6' stay whole."""
    out = []
    for word in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower().replace("’", "'")):
        if word in STOP:
            continue
        if word.isalpha() and len(word) > 3:
            word = re.sub(r"(?:ies)$", "y", re.sub(r"ly$", "", word) if len(word) > 5 else word)
            word = re.sub(r"(?:ing|ed|es|s|e)$", "", word) if len(word) > 4 else re.sub(r"s$", "", word)
            word = re.sub(r"([b-df-hj-np-tv-z])\1$", r"\1", word)
        out.append(word)
    return out


class BM25:
    def __init__(self, texts, k1=1.4, b=0.6):
        self.docs = [Counter(tokens(t)) for t in texts]
        self.length = np.array([sum(d.values()) for d in self.docs], dtype=float)
        self.mean = self.length.mean() if len(texts) else 1.0
        self.k1, self.b, self.posting = k1, b, defaultdict(list)
        for i, d in enumerate(self.docs):
            for word, n in d.items():
                self.posting[word].append((i, n))
        total = len(texts)
        self.idf = {w: math.log(1 + (total - len(p) + 0.5) / (len(p) + 0.5)) for w, p in self.posting.items()}
        self.unknown = math.log(1 + (total + 0.5) / 0.5)

    def scores(self, query):
        out = np.zeros(len(self.docs))
        for word in set(tokens(query)):
            for i, n in self.posting.get(word, ()):
                out[i] += self.idf[word] * n * (self.k1 + 1) / (n + self.k1 * (1 - self.b + self.b * self.length[i] / self.mean))
        return out

    def coverage(self, query, i):
        """The share of the query's information that document i contains. Unknown words count as missing."""
        words = set(tokens(query))
        weight = {w: self.idf.get(w, self.unknown) for w in words}
        return sum(v for w, v in weight.items() if w in self.docs[i]) / max(sum(weight.values()), 1e-9)


def fuse(rankings, k=60):
    """Reciprocal rank fusion of several lists of ids, best first."""
    score = defaultdict(float)
    for ranking in rankings:
        for place, item in enumerate(ranking):
            score[item] += 1 / (k + place + 1)
    return sorted(score, key=lambda i: -score[i])


@dataclass
class Passage:
    document: str
    page: int
    heading: str
    text: str

    @property
    def searchable(self):
        return f"{self.document}\n{self.heading}\n{self.heading}\n{self.text}"


IN_PICTURES = "Words in the pictures of this page:"


def passages(pages, size=220, overlap=50):
    """One passage per page, or several overlapping ones where a page is long."""
    out = []
    for p in pages:
        words = list(re.finditer(r"\S+", p.text))
        start = 0
        while start == 0 or start + overlap < len(words):
            part = words[start:start + size]
            if part:
                out.append(Passage(p.document, p.number, p.heading, p.text[part[0].start():part[-1].end()]))
            if start + size >= len(words):
                break
            start += size - overlap
        if p.pictures:
            out.append(Passage(p.document, p.number, p.heading, f"{IN_PICTURES} {p.pictures}"))
    return out


class Library:
    """Everything that is known about the manuals."""

    def __init__(self, pages, figures, trees, vectors=None, source=""):
        self.pages, self.figures, self.trees = pages, figures, trees
        self.passages = passages(pages)
        self.text = BM25([p.searchable for p in self.passages])
        self.figure = BM25([self.figure_text(f, 3) if f.page > 1 else "" for f in figures])
        self.tree = BM25([self.tree_text(t) for t in trees])
        self.vectors = vectors or {}                 # unit vectors for "passages", "figures" and "trees", when embedded
        self.names = self.distinctive_names()
        self.source = source                         # the folder with the PDF files
        self.fault_of = defaultdict(list)            # links from a page to the faults it belongs to
        for i, t in enumerate(trees):
            for page in t.pages:
                self.fault_of[t.document, page].append(i)

    @staticmethod
    def figure_text(figure, repeat=1):
        return f"{figure.document} {' '.join([figure.caption] * repeat)} {figure.description} {figure.text}"

    def embed(self, embedder):
        self.vectors = {"passages": embedder([p.searchable for p in self.passages]),
                        "figures": embedder([self.figure_text(f) for f in self.figures]),
                        "trees": embedder([self.tree_text(t) for t in self.trees])}

    def ranked(self, name, items, lexical, document, query_vector, depth=40):
        """Ids of the items, best first: by words, and also by meaning when there are vectors."""
        mask = self.allowed(items, document)
        lexical = np.where(mask, lexical, 0)
        rankings = [[int(i) for i in np.argsort(-lexical)[:depth] if lexical[i] > 0]]
        if query_vector is not None and len(self.vectors.get(name, ())):
            similar = np.where(mask, self.vectors[name] @ query_vector, -1)
            rankings.append([int(i) for i in np.argsort(-similar)[:depth] if mask[i]])
        return fuse(rankings)

    @staticmethod
    def tree_text(tree):
        causes = " ".join(c.title for c in tree.root.children)
        return f"{tree.document} {tree.title} {tree.title} {tree.title} {causes}"

    def distinctive_names(self):
        """Words that point to one manual, such as its maker or model: from its name or cover, and rare in the others."""
        used = defaultdict(Counter)
        for i, p in enumerate(self.passages):
            for word in self.text.docs[i]:
                used[word][p.document] += 1
        first = {}
        for p in self.pages:
            first.setdefault(p.document, p)
        return {word: name for name, p in first.items() for word in set(tokens(f"{name} {p.heading}"))
                if len(word) > 1 and used[word][name] >= 0.9 * sum(used[word].values()) and sum(used[word].values()) > 2}

    def focus(self, query):
        """The manual that a query names, and the query without that name. (None, query) when it names none, or several."""
        named = {w for w in tokens(query) if w in self.names}
        documents = {self.names[w] for w in named}
        if len(documents) != 1:
            return None, query
        rest = " ".join(w for w in re.findall(r"[\w.#]+", query) if not set(tokens(w)) & named)
        return (documents.pop(), rest) if tokens(rest) else (None, query)

    @property
    def documents(self):
        return list(dict.fromkeys(p.document for p in self.pages))

    def allowed(self, items, document):
        return np.array([document is None or x.document == document for x in items], dtype=bool)

    def search(self, query, top=6, document=None, query_vector=None, links=True):
        """The best passages. Links add the other pages of a fault when the best page belongs to one."""
        lexical = self.text.scores(query)
        order = self.ranked("passages", self.passages, lexical, document, query_vector)
        if links and order:
            order = self.follow_links(order, lexical, top)
        return [self.passages[i] for i in order[:top]]

    def follow_links(self, order, lexical, top):
        """Replace the end of the list by the best other pages of the fault that the first page belongs to."""
        best = self.passages[order[0]]
        faults = self.fault_of.get((best.document, best.page))
        if not faults:
            return order
        pages = {p for f in faults for p in self.trees[f].pages}
        linked = [i for i, p in enumerate(self.passages) if p.document == best.document and p.page in pages and i not in order[:top - 2]]
        linked.sort(key=lambda i: -lexical[i])
        keep = order[:top - 2]
        return list(dict.fromkeys(keep + linked[:2] + order[top - 2:]))

    def find_figure(self, query, document=None, top=5, query_vector=None):
        """The best figures, each with the share of the query that it covers."""
        order = self.ranked("figures", self.figures, self.figure.scores(query), document, query_vector)[:top]
        return [(self.figures[i], self.figure.coverage(query, i)) for i in order]

    def similar_trees(self, query, document=None, query_vector=None, top=6):
        order = self.ranked("trees", self.trees, self.tree.scores(query), document, query_vector)
        return [self.trees[i] for i in order[:top]]

    def nearest_figure(self, query, document, query_vector, least=0.7):
        """The figure that is closest in meaning, when it is close enough. Values in a drawing are often missing from the text."""
        if not len(self.vectors.get("figures", ())):
            return None
        close = np.where(self.allowed(self.figures, document), self.vectors["figures"] @ query_vector, -1)
        return self.figures[int(np.argmax(close))] if np.max(close) >= least else None

    def fault_by_meaning(self, query, document, query_vector, least=0.6, margin=0.08):
        """The fault that a statement describes, or None.

        A fault table is only about faults, so its text is close to a described symptom. When a page of the manuals is
        clearly closer than the best fault, the statement is about something else.
        """
        if not len(self.vectors.get("trees", ())):
            return None
        trees = self.similar_trees(query, document, query_vector, top=1)
        if not trees:
            return None
        fault = float(self.vectors["trees"][self.trees.index(trees[0])] @ query_vector)
        pages = float(np.max(np.where(self.allowed(self.passages, document), self.vectors["passages"] @ query_vector, -1)))
        return trees[0] if fault >= least and fault >= pages - margin else None

    def find_tree(self, query, document=None):
        """The fault tree for a query, by its code or by its words. Returns (tree, coverage) or (None, 0)."""
        for code in re.findall(r"\b(?=[0-9A-Fa-f]*\d)[0-9A-Fa-f]{4}\b", query):
            for t in self.trees:
                if t.code == code.upper() and document in (None, t.document):
                    return t, 1.0
        scores = self.tree.scores(query)
        if len(scores):
            scores[~self.allowed(self.trees, document)] = 0
            i = int(np.argmax(scores))
            if scores[i] > 0:
                return self.trees[i], self.tree.coverage(query, i)
        return None, 0.0

    def closeness(self, query, text):
        """How much of the query's information a short text holds, from 0 to 1. It says nothing about probability."""
        words, own = set(tokens(query)), set(tokens(text))
        weight = {w: self.tree.idf.get(w, self.tree.unknown) for w in words}
        return sum(v for w, v in weight.items() if w in own) / max(sum(weight.values()), 1e-9)

    def coverage(self, query, found):
        """How much of the query the best of the found passages holds."""
        where = {(p.document, p.page, p.text): i for i, p in enumerate(self.passages)}
        return max((self.text.coverage(query, where[p.document, p.page, p.text]) for p in found[:3]), default=0.0)

    def save(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        data = {"pages": [asdict(p) for p in self.pages], "figures": [asdict(f) for f in self.figures],
                "trees": [asdict(t) for t in self.trees], "source": str(self.source)}
        (folder / "library.json").write_text(json.dumps(data, ensure_ascii=False))
        (folder / "vectors.npz").unlink(missing_ok=True)
        if self.vectors:
            np.savez_compressed(folder / "vectors.npz", **self.vectors)

    @classmethod
    def load(cls, folder):
        folder = Path(folder)
        data = json.loads((folder / "library.json").read_text())
        vectors = dict(np.load(folder / "vectors.npz")) if (folder / "vectors.npz").exists() else None
        return cls([Page(**p) for p in data["pages"]], [Figure(**f) for f in data["figures"]],
                   [Tree(t["document"], t["code"], node(t["root"])) for t in data["trees"]], vectors, data.get("source", ""))


def node(data):
    return Node(data["title"], data["page"], [node(c) for c in data["children"]])
