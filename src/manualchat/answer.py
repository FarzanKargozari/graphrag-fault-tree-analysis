"""Decide how to answer a question, and answer it from the manuals only."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import guard, look, ollama, rerank
from .index import IN_PICTURES, Library, Passage, tokens
from .reader import Figure
from .trees import Tree

NOT_FOUND = "I could not find this in the manuals."
MIN_COVERAGE = 0.45      # below this share of the question's words, the manuals do not cover it
CAPTION = 8              # what a caption in the words of the question adds to the reranker's score of its page
SHOW = re.compile(r"\b(show|picture|figure|diagram|drawing|image|photo|schematic|illustration)\b|look(?:s)? like|\bwhere (?:is|are)\b|\b(?:want|like|need|let me) (?:to )?see\b", re.I)
ASK = re.compile(r"^\s*(?:how (?:often|much|many|long|do i (?:replace|install|clean|calibrate|change|adjust|set))|what (?:is|are) the|what (?:should|must|can) i|which|when|who)\b", re.I)
HOW = re.compile(r"^\s*how (?:do|can|should|to)\b", re.I)
QUESTION = re.compile(r"^\s*(?:how|what|which|when|who|where|can|could|may|is|are|do|does|did|list|explain|describe)\b", re.I)
FAULT = re.compile(r"\b(fault|failure|error|alarm|problem|troubleshoot\w*|broken|damaged?|leak\w*|noisy?|noise|stuck|slow|poor|unclear)\b"
                   r"|\b(?:not|no|never|won'?t|doesn'?t|does not|cannot|can'?t|isn'?t|stopped|keeps|too)\b|\bwhy\b", re.I)
UNBACKED = "⚠"
SAME_PICTURE = "This picture is in the manual:"
PICTURE = set(tokens("show see look picture figure diagram drawing image photo want where"))
PLAIN = PICTURE | set(tokens("part device machine thing screen page name called find which"))     # "What is this part?" asks nothing more
SYSTEM = f"""You answer questions about industrial machines for a technician. Use only the numbered sources.
Rules:
- Answer in full sentences. Do not write source numbers, the app adds them.
- Copy numbers, units and codes exactly.
- A subject can run over several sources. Then use all of them, and start with what the thing is before its details.
- If the sources do not answer the question, reply exactly: {NOT_FOUND}
- If the question asks why, or how to fix something, and the sources do not say it, write "The manual does not say why." or "The manual does not say how to fix it." Then tell only what it does say about it.
- Never join two facts with "because" unless the source does so. Add no advice and no conclusions of your own.
- Do not mention page numbers.
- Be short: at most 6 sentences, or a numbered list for steps. No introduction."""


@dataclass
class Answer:
    kind: str                                         # "text", "figure", "fault" or "none"
    text: str
    sources: list[Passage] = field(default_factory=list)
    figure: Figure | None = None
    tree: Tree | None = None
    others: list[Tree] = field(default_factory=list)  # other faults on the pages found
    warning: str = ""
    by_model: bool = False


def route(question, library: Library, document=None):
    """Choose 'figure', 'fault' or 'text'. An exact fault code always wins, then a request to see something."""
    if document is None:
        document, question = library.focus(question)
    tree, coverage = library.find_tree(question, document)
    if coverage == 1.0 and tree and tree.code and tree.code.lower() in question.lower():
        return "fault"
    show = SHOW.search(question)
    before = question[:show.start()] if show else ""
    asks = show and (show.group().lower().startswith("where") and QUESTION.search(before)       # "How many are there and where are they?" wants words
                     or show.group().lower() == "show" and re.match(r"\s*(?:what|when|why|how|which|does|do)\b", before, re.I))    # so does "What does the screen show?"
    if show and not asks:
        return "figure"
    if tree and not ASK.search(question) and coverage >= (0.5 if FAULT.search(question) else 0.75):
        return "fault"
    return "text"


WORDS = dict(zip("one two three four five six seven eight nine ten eleven twelve".split(), map(str, range(1, 13)), strict=True))


def numbers(text):
    """The numbers in a text, also those written as words. List numbers such as '2.' at the start of a line do not count."""
    text = re.sub(r"^\s*\d+[.)]\s", " ", text, flags=re.M)
    return set(re.findall(r"\d+(?:[.,]\d+)?", text)) | {WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS}


def words_of(text):
    return {WORDS.get(w, w) for w in tokens(text)}


def support(line, question, source):
    """How well a source backs a line of an answer, from 0 to 1. The question decides between equal sources."""
    own, page = words_of(line), f"{source.document} {source.heading} {source.text}"
    if not own or not numbers(line) <= numbers(page):
        return 0.0
    asked, held = words_of(question), words_of(page)
    return 0.8 * len(own & held) / len(own) + 0.2 * len(asked & held) / max(len(asked), 1)


def sentences(text):
    """The sentences of an answer, each with what follows it: a space or a new line."""
    parts = re.split(r"(\s*\n\s*|(?<=[^\d\s][.!?])\s+(?=[A-Z]))", text.strip())
    return [(parts[i], parts[i + 1] if i + 1 < len(parts) else "") for i in range(0, len(parts), 2) if parts[i].strip()]


def cite(text, question, sources, enough=0.55, doubtful=0.4, asked=""):
    """Give each sentence of an answer the source that backs it best. Returns (text, sources used, warning).

    The app does this itself, because a small language model writes [1] whatever its source was. A sentence that no source
    backs gets a mark, because such a model likes to add its own conclusions. `asked` is the question in the words of the user.
    """
    text = re.sub(r" *\[[\d,\s]+\]", "", text)
    text = re.sub(r",?(?: (?:as|and) (?:mentioned|stated|shown|described|detailed))?(?: (?:on|in|at|from)) page \d+(?: of \d+)?", "", text)   # printed numbers differ
    parts, home, weak, kept, left_out = sentences(text), [], [], [], 0
    for part, gap in parts:
        scores = [support(part, question, s) for s in sources]
        order = sorted(range(len(sources)), key=lambda i: (-round(scores[i], 2), i))
        best, plain = order[0], re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", part).strip()
        checked = re.sub(r"^The manuals? do(?:es)? not say (?:why|how to fix it)\W*(?:(?:but|only)\b(?: that)?)?\s*", "", plain)
        low, wrong = scores[best] < doubtful, False
        if not checked:
            low = False                                  # it only says that the manual is silent
        elif len(words_of(part)) > 2 and not part.rstrip().endswith(":"):
            read = [f"{sources[i].heading}.\n{sources[i].text}" for i in order[:2]]
            reason = guard.invents_reason(checked, "\n".join(read))
            shared = len(words_of(checked) & words_of(read[0])) / max(len(words_of(checked)), 1)
            flat = " ".join(re.findall(r"\w+", read[0].lower()))
            if low or reason or " ".join(re.findall(r"\w+", checked.lower())) not in flat:              # a sentence in the words of the page needs no second look
                sure = [x for t in read if (x := guard.follows(checked, t, asked)) is not None]
                if sure and scores[order[sure.index(max(sure))]] >= enough:
                    best = order[sure.index(max(sure))]      # two pages with the same words: the one that says it
                low = low or reason or bool(sure) and max(sure) < guard.UNSURE
                wrong = bool(sure) and max(sure) < guard.WRONG and shared < 0.7     # left out only when its words are missing too
        if wrong and plain == part.strip():              # a step of a list keeps its place with a mark, a hole in a procedure is dangerous
            left_out += 1
            continue
        kept.append((part, gap))
        opens = part.rstrip().endswith(":")              # "Follow these steps:" belongs to the source of the steps
        home.append(best if scores[best] >= enough and not opens else None)
        weak.append(low)
    parts = kept
    if left_out and not parts:
        return "", sources[:3], ""
    used = list(dict.fromkeys(h for h in home if h is not None))
    if not used:
        return text.strip(), sources[:5], "No page clearly backs this answer. Check it against the pages below."
    out, doubt = "", False
    for i, ((part, gap), h, low) in enumerate(zip(parts, home, weak, strict=True)):
        mark = ""
        if low and not part.rstrip().endswith(":") and len(words_of(part)) > 2:
            mark, doubt = f" {UNBACKED}", True
        elif h is not None and (i + 1 == len(home) or home[i + 1] != h):      # a run of sentences from one page gets one mark, at its end
            mark = f" [{used.index(h) + 1}]"
        out += part + mark + gap
    missing = sorted(numbers(text) - numbers(" ".join(f"{s.document} {s.heading} {s.text}" for s in (sources[u] for u in used))))
    warning = f"Not found on the cited pages: {', '.join(missing)}. Check before you use it." if missing else ""
    if doubt:
        warning = f"The pages do not clearly say what is marked with {UNBACKED}. {warning}".strip()
    if left_out:
        warning = f"{left_out} sentence{'s were' if left_out > 1 else ' was'} left out, because the pages do not say it. {warning}".strip()
    return out, [sources[u] for u in used], warning


def answer(question, library: Library, document=None, mode="auto", use_model=True, photo="", match=None):
    """Answer from the manuals. `photo` holds what was read from, or seen in, a picture that the user sent.

    `match` is the figure of the manuals that this picture shows, when it was found there.
    """
    more = set(tokens(question)) - PLAIN or re.search(r"\b(?:how|why|when)\b", question, re.I)     # asks more than what the picture is
    if match and (mode == "figure" or mode == "auto" and not more):
        return Answer("figure", f"{SAME_PICTURE} {match.caption}", figure=match)
    if match:
        photo = f"{match.caption}. {match.description} {photo}"
    query = f"{question} {photo}".strip()
    kind = route(query if not question else question, library, document) if mode == "auto" else mode
    if match and kind == "figure":
        kind = "text"                                  # the figure is known, so the question is about what it shows
    if photo and mode == "auto" and exact_code(photo, library, document):
        kind = "fault"
    if document is None:
        document, query = library.focus(query)
    vector = None
    if use_model and library.vectors:
        try:
            vector = ollama.embed([query], "query")[0]
        except ollama.NotRunning:
            pass
    tree = exact_code(photo, library, document)
    statement = mode == "auto" and not QUESTION.search(question or "what")
    if vector is not None and statement and kind != "figure" and not tree and not exact_code(query.upper(), library, document):
        tree = library.fault_by_meaning(query, document, vector)    # a statement about the machine: is it a known fault?
        kind = "fault" if tree else "text"
    if kind == "figure":
        figure = choose_figure(query, library, document, vector, use_model, f"{question} {photo}".strip())
        if figure:
            return Answer("figure", figure.caption, figure=figure)
        if mode == "figure":
            return Answer("none", NOT_FOUND)
    if kind == "fault" and mode == "auto" and not tree and HOW.search(question) and not FAULT.search(question):
        kind = "text"                                  # a question about how to do something is no fault
    if kind == "fault":
        tree = tree or library.find_tree(query, document)[0]
        coded = tree and tree.code and tree.code.lower() in query.lower()
        others = [] if coded else [t for t in library.similar_trees(query, document, vector) if t is not tree][:3]
        if tree:
            lines = [f"{i}. {c.title} (page {c.page})" for i, c in enumerate(tree.root.children, 1)]
            return Answer("fault", "\n".join(lines), tree=tree, others=others)
    result = write(question, query, library, document, vector, use_model, photo, match)
    tree = tree_behind(result, library) if statement else None
    if tree:
        others = [t for t in library.similar_trees(query, document, vector) if t is not tree][:3]
        return Answer("fault", result.text, result.sources, tree=tree, others=others, by_model=True)
    if result.kind == "text":
        result.figure = match or figure_beside(result, query, library, document, vector)
    elif mode == "auto" and vector is not None:
        near = library.nearest_figure(query, document, vector)
        if near:                                       # some figure is close, so let the reranker choose which one
            near = best_figure(rerank.score(f"{question} {photo}".strip(), library, query, document, vector), question or query, query, library) or near
            return Answer("figure", "The text of the manuals does not answer this, but this figure is close to your question.", figure=near)
    return result


def exact_code(text, library, document):
    """The tree whose fault code stands in the text, or None."""
    codes = re.findall(r"\b[0-9A-F]{4}\b", text or "")
    return next((t for t in library.trees if t.code in codes and document in (None, t.document)), None)


def description(tree, library):
    """What the manual says about a fault, in its own words: the text under a heading such as 'Description' on the page of the fault."""
    page = next((p.text for p in library.pages if (p.document, p.number) == (tree.document, tree.root.page)), "")
    found = re.search(r"^(?i:description|meaning|explanation)\s*:?\s*\n(.+?)(?=^[A-Z][A-Z &/-]{6,}$|\Z)", page, re.S | re.M)
    return re.sub(r"\s+", " ", found.group(1)).strip() if found else ""


def safety(result, library, most=3):
    """The safety warnings on the pages of an answer or a fault tree, as (text, page). The most serious come first."""
    pages = [(s.document, s.page) for s in result.sources]
    if result.tree:
        pages += [(result.tree.document, n.page) for n in result.tree.root.walk()]
    text = {(p.document, p.number): p.text for p in library.pages}
    found = {}
    for page in dict.fromkeys(pages):
        for line in guard.warnings(text.get(page, "")):
            found.setdefault(line, page[1])
    return sorted(found.items(), key=lambda x: ("DANGER", "WARNING", "CAUTION").index(guard.level(x[0])))[:most]


def tree_behind(result, library):
    """The fault that a written answer is about: it stands on the page of the first source, and the answer names it."""
    if not result.by_model or not result.sources:
        return None
    first = result.sources[0]
    trees = [t for t in library.trees if (t.document, t.root.page) == (first.document, first.page)]
    named = [(len(own & words_of(result.text)) / len(own), t) for t in trees if (own := words_of(t.root.title))]
    share, tree = max(named, key=lambda x: x[0], default=(0, None))
    return tree if share >= 0.6 else None


def figure_beside(result, query, library, document=None, vector=None):
    """A figure to show with a text: one whose caption says what was asked, or the best one on the page of the first source."""
    if not result.sources:
        return None
    named = [f for f, _ in library.find_figure(query, document, query_vector=vector) if caption_match(query, f.caption) >= 0.75]
    if named:
        return max(named, key=lambda f: caption_match(query, f.caption))
    first, wanted = result.sources[0], words_of(f"{query} {result.text}")
    there = [f for f in library.figures if (f.document, f.page) == (first.document, first.page) and f.page > 1]
    best = max(there, key=lambda f: len(wanted & words_of(f"{f.caption} {f.description} {f.text}")), default=None)
    asked = words_of(query) - PICTURE
    fits = best and len(asked & words_of(f"{best.caption} {best.description} {best.text}")) >= 0.5 * len(asked)
    return best if fits else None                      # a picture that only stands on the same page would distract


def caption_match(query, caption):
    """How well a caption says what was asked, and nothing else: the F1 score of their words, from 0 to 1."""
    asked, own = (set(tokens(re.sub(r"\b(?:fig(?:ure)?|chapter|section)\b[\s.]*[\w.-]*\d[\w.-]*|\b\d+(?:\.\d+)*\b", " ", t, flags=re.I))) - PICTURE
                  for t in (query, caption))
    return 2 * len(asked & own) / max(len(asked) + len(own), 1)


def best_figure(scores, question, query, library):
    """The figure with the best sum of its page's score from the reranker and its caption. None without scores.

    When pages are close to each other, the vision model looks at them and decides.
    """
    there = [f for f in library.figures if f.page > 1 and (f.document, f.page) in (scores or {})]
    if not there:
        return None
    value, best = {}, {}
    for f in there:
        page, v = (f.document, f.page), scores[f.document, f.page] + CAPTION * caption_match(query, f.caption)
        if v > value.get(page, -math.inf):
            value[page], best[page] = v, f
    return best[look.decide(question, value, library.source)]


def choose_figure(query, library, document, vector, use_model, question=""):
    """The figure whose page and caption fit the question best. Without a reranker, a clear caption or the language model decides."""
    found = [(f, c) for f, c in library.find_figure(query, document, query_vector=vector) if vector is not None or c >= 0.3]
    if not found or max(c for _, c in found) < 0.3:
        return None
    chosen = best_figure(rerank.score(question or query, library, query, document, vector), question or query, query, library)
    if chosen:
        return chosen
    match = [caption_match(query, f.caption) for f, _ in found]
    best = max(range(len(found)), key=lambda i: (match[i], -i))
    if match[best] >= (0.65 if best == 0 else 0.75) or not use_model:
        return found[best][0] if match[best] >= 0.65 else found[0][0]
    try:
        return found[ollama.pick(query, [f"{f.caption}. {f.description or f.text[:200]} ({f.document}, page {f.page})" for f, _ in found])][0]
    except ollama.NotRunning:
        return found[0][0]


def best_sources(question, query, library, document, vector, top=6):
    """The passages that the language model reads. With a reranker, one from each of the pages that fit the question best."""
    scores = rerank.score(question, library, query, document, vector)
    if not scores:
        return library.search(query, top, document, vector)
    order = library.ranked("passages", library.passages, library.text.scores(query), document, vector)
    first = {}
    text_first = sorted((library.passages[i] for i in order), key=lambda p: p.text.startswith(IN_PICTURES))
    for p in text_first + library.passages:      # the best passage of each page, its own text before the words in its pictures
        first.setdefault((p.document, p.page), p)
    return [first[page] for page in sorted(scores, key=lambda p: -scores[p]) if page in first][:top]


def goes_on(passage):
    """True when a passage starts in the middle of a subject: its own heading comes later, or not at all."""
    head = " ".join(re.findall(r"\w+", passage.heading.split(" / ")[-1].lower()))[:40]
    return head not in " ".join(re.findall(r"\w+", passage.text.lower()))[:250 + len(head)]


def with_neighbours(sources, library, top=2, most=8):
    """The sources, with the page before or after the best ones when the subject runs over the edge of the page."""
    text = [p for p in library.passages if not p.text.startswith(IN_PICTURES)]
    place = {id(p): i for i, p in enumerate(text)}
    out = []
    for rank, source in enumerate(sources):
        at = place.get(id(source)) if rank < top else None
        around = [source]                              # in the order of the manual, as a person reads
        if at is not None and at > 0 and goes_on(source):
            around.insert(0, text[at - 1])
        if at is not None and at + 1 < len(text) and goes_on(text[at + 1]):
            around.append(text[at + 1])
        out += [p for p in around if p.document == source.document and p not in out and (p is source or p not in sources[:top])]
    return out[:max(most, len(sources))]


def with_pictures(passage, library, most=600):
    """The passage together with the words inside the pictures of its page."""
    page = next(p for p in library.pages if (p.document, p.number) == (passage.document, passage.page))
    if not page.pictures or passage.text.startswith(IN_PICTURES):
        return passage
    return Passage(passage.document, passage.page, passage.heading, f"{passage.text}\n{IN_PICTURES} {page.pictures[:most]}")


def write(question, query, library, document, vector, use_model, photo, match=None):
    """A written answer from the best passages, or the passages themselves when no language model runs."""
    sources = best_sources(f"{question} {photo}".strip(), query, library, document, vector)
    if match:                                          # the page that the photo shows comes first
        page = sorted((p for p in library.passages if (p.document, p.page) == (match.document, match.page)), key=lambda p: p.text.startswith(IN_PICTURES))
        sources = page[:2] + [s for s in sources if s not in page]
    if not sources or (not match and vector is None and library.coverage(query, sources) < MIN_COVERAGE):   # else the model decides
        return Answer("none", NOT_FOUND)
    if use_model:
        read = [with_pictures(s, library) for s in with_neighbours(sources, library)]
        prompt = "\n\n".join(f"[{i}] {s.document}, page {s.page}. {s.heading}\n{s.text}" for i, s in enumerate(read, 1))
        seen = f"\n\nThe user sent a photo. It shows: {photo}" if photo else ""
        try:
            text = ollama.chat(SYSTEM, f"Sources:\n\n{prompt}{seen}\n\nQuestion: {question or 'What do the manuals say about this?'}")
        except ollama.NotRunning:
            pass
        else:
            if NOT_FOUND.rstrip(".").lower() in text.lower():
                return Answer("none", NOT_FOUND, by_model=True)
            if re.search(r"[A-Za-z0-9]", re.sub(r"\[[\d,\s]+\]", "", text)):
                text, used, warning = cite(text, query, read, asked=question)
                if not text:                           # nothing of the answer was in the manual
                    return Answer("none", NOT_FOUND, used, by_model=True)
                return Answer("text", text, used, warning=warning, by_model=True)
    return Answer("text", "These pages match your question best:", sources[:5])
