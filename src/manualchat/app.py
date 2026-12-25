"""Chat with the manuals: streamlit run src/manualchat/app.py"""
import os
import re
import sys
from base64 import b64encode
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manualchat import guard, match, ollama, photo, treeview  # noqa: E402
from manualchat.answer import Answer, answer, description, safety  # noqa: E402
from manualchat.build import DEFAULT  # noqa: E402
from manualchat.index import Library  # noqa: E402
from manualchat.pdf import files, page_image  # noqa: E402
from manualchat.reader import short_name  # noqa: E402

INDEX = Path(os.getenv("MANUAL_INDEX", DEFAULT))
NAME, MARK = "Maintenance Copilot", str(Path(__file__).with_name("mark.svg"))
LOGO = f'<img alt="" src="data:image/svg+xml;base64,{b64encode(Path(MARK).read_bytes()).decode()}">'
MODES = {"Choose for me": "auto", "Written answer": "text", "Figure": "figure", "Fault tree": "fault"}


@st.cache_resource
def load(folder, changed):
    return Library.load(folder)


def name(document):
    """What the screen calls a manual: a number, or its real name when the setting is on."""
    return short_name(document) if st.session_state.get("names") else f"Manual {library.documents.index(document) + 1}"


def without_names(text):
    """An answer with 'Manual 2' in place of the name of the manual, unless the setting is on."""
    for document in library.documents:
        for known in (document, short_name(document)):
            text = re.sub(re.escape(known), name(document), text, flags=re.I)
    return text


def show_page(library, document, number, label, opened=False):
    """A folded picture of the source page, so that every answer can be checked."""
    file = files(library.source).get(document)
    with st.expander(label, expanded=opened):
        if file:
            st.image(page_image(file, number))
        else:
            st.caption("The PDF file is not in the folder that the index was built from.")


def open_tree(tree):
    st.session_state["turns"] += [{"role": "user", "text": tree.title},
                                  {"role": "assistant", "result": Answer("fault", "", tree=tree), "question": tree.title}]
    st.session_state["scroll"] = True


def examples(library, document):
    """Questions to start with, taken from the manuals themselves: figures and faults with a clear name."""
    def clear(names):
        return [n for n in dict.fromkeys(names) if 15 < len(n) < 60 and not re.search(r"[#/{}]|\d\.\s*\d", n)]
    shown = [d for d in library.documents if document in (None, d)]
    faults = [n for d in shown for n in clear(t.title.strip() for t in library.trees if t.document == d)[:1 if len(shown) > 1 else 2]]
    figures = [n for d in shown for n in clear(re.sub(r"^fig[^a-z]*", "", f.caption, flags=re.I) for f in library.figures
                                               if f.document == d and re.match("fig", f.caption, re.I))[:4]]
    figures = figures[:2 if faults else 4]
    return [(f"Show me {n}", ":material/schema:") for n in figures] + [(n, ":material/troubleshoot:") for n in faults[:4 - len(figures)]]


def show(turn, library, number=0):
    if turn["role"] == "user":
        if turn.get("photo"):
            st.image(turn["photo"], width=260)
        st.markdown(turn["text"] or "_Photo_")
        return
    result = turn["result"]
    orders = safety(result, library) if result.kind in ("text", "fault") else []
    for word in ("DANGER", "WARNING", "CAUTION"):
        if lines := [f"- {without_names(line)} (page {page})" for line, page in orders if guard.level(line) == word]:
            with st.container(key=f"safety-{word.lower()}-{number}"):
                st.markdown(":material/warning: **Safety, from the manual**\n" + "\n".join(lines))
    if turn.get("seen"):
        st.caption(f"Read from the photo: {turn['seen'][:400]}")
    if result.kind == "figure":
        figure = result.figure
        if result.text != figure.caption:
            st.markdown(without_names(result.text))
        st.markdown(f"**{name(figure.document)}, page {figure.page}**")
        st.image(str(INDEX / "figures" / figure.file), caption=figure.caption)
        show_page(library, figure.document, figure.page, "Whole page")
    elif result.kind == "fault":
        tree = result.tree
        st.markdown(f"**Fault tree: {tree.title}**  \n{name(tree.document)}")
        if result.by_model:
            st.markdown(without_names(result.text))
        elif about := description(tree, library):
            st.markdown(without_names(about))
        st.iframe(treeview.page(tree, turn["question"], library))
        show_page(library, tree.document, tree.root.page, f"Source: page {tree.root.page}")
    else:
        st.markdown(without_names(result.text))
        if result.warning:
            st.warning(result.warning)
        if result.figure:
            st.image(str(INDEX / "figures" / result.figure.file), caption=f"{result.figure.caption} (page {result.figure.page})", width=620)
        for i, s in enumerate(result.sources, 1):
            show_page(library, s.document, s.page, f"[{i}] {name(s.document)}, page {s.page}" + (f": {s.heading}" if s.heading else ""), opened=i == 1 and not result.figure)
    if result.others:
        st.caption("Not this fault? These are close too:" if result.tree else "Faults that may be close:")
        for i, other in enumerate(result.others):
            st.button(f"{other.title} ({name(other.document)})", key=f"other-{number}-{i}", on_click=open_tree, args=(other,))


st.set_page_config(page_title=NAME, page_icon=MARK, layout="wide")
st.html("""<style>
  [data-testid="stMainBlockContainer"] {max-width: 860px; padding-top: 3.5rem}
  [data-testid="stBottomBlockContainer"] {max-width: 860px; padding-bottom: 1.2rem}
  [data-testid="stElementContainer"], [data-testid="stFullScreenFrame"], [data-testid="stImage"], [data-testid="stImageContainer"],
  [data-testid="stImage"] img {max-width: 100% !important; height: auto}
  [data-testid="stSidebarHeader"] {height: 2.5rem; margin: 0}
  [data-testid="stSidebar"] {border-right: 1px solid #e2e8f0}
  .brand {display: flex; gap: .7rem; align-items: center; margin-bottom: .6rem} .brand img {flex: none; width: 38px; height: 38px}
  .brand b {display: block; font-size: 1rem; line-height: 1.25; color: #0f172a} .brand span {font-size: .78rem; color: #64748b}
  .mark {text-align: center} .mark img {width: 56px; height: 56px}
  [data-testid="stSidebar"] button[kind="primary"]:disabled {background: #fff; color: #94a3b8; border: 1px solid #e2e8f0}
  [data-testid="stChatMessage"] {background: none; padding: 0.5rem 0}
  [data-testid="stChatInput"] > div {border-radius: 1.5rem; background: #fff; box-shadow: 0 2px 12px rgba(15, 23, 42, .09)}
  [class*="st-key-asked-"] {background: #e8f3f4; border-radius: 1.25rem; padding: .7rem 1.1rem; width: fit-content !important; max-width: 80%; margin-left: auto}
  [class*="st-key-safety-"] {border-left: 5px solid var(--edge); background: var(--fill); border-radius: 10px; padding: .8rem 1.1rem}
  [class*="st-key-safety-danger"] {--edge: #c62828; --fill: #fdecec} [class*="st-key-safety-warning"] {--edge: #e8710a; --fill: #fff1e3}
  [class*="st-key-safety-caution"] {--edge: #e0b000; --fill: #fffae0}      /* the colours of the ANSI signal words */
  .st-key-start {padding-top: 13vh}
  .st-key-start h1, .st-key-start p {text-align: center} .st-key-start h1 {font-size: 2.1rem; font-weight: 650} .st-key-start [data-testid="stMarkdown"] p {color: #64748b}
  .st-key-start button {justify-content: flex-start; text-align: left; padding: .8rem 1rem; box-shadow: 0 1px 3px rgba(15, 23, 42, .05)}
  .st-key-start button:hover {background: #f0f8f8; border-color: #0f6b74}
</style>""")
if not (INDEX / "library.json").exists():
    st.error(f"There is no index in {INDEX}. Build it first: python -m manualchat.build <folder with PDF files>")
    st.stop()
library = load(str(INDEX), (INDEX / "library.json").stat().st_mtime)
turns = st.session_state.setdefault("turns", [])

with st.sidebar:
    st.html(f'<div class="brand">{LOGO}<div><b>{NAME}</b><span>Answers from your manuals</span></div></div>')
    if st.button("New chat", icon=":material/add:", type="primary", width="stretch", disabled=not turns):
        turns.clear()
        st.rerun()
    chosen = st.selectbox(":material/menu_book: Search in", [None, *library.documents], format_func=lambda d: name(d) if d else "All manuals")
    mode = MODES[st.selectbox(":material/auto_awesome: Type of answer", list(MODES))]
    running = ollama.installed(ollama.CHAT)
    with st.expander("Settings", icon=":material/tune:"):
        use_model = st.toggle("Write answers with the language model", value=running, disabled=not running)
        st.toggle("Show the names of the manuals", key="names")
        st.page_link("pages/1_Check_questions.py", label="Check the test questions", icon=":material/fact_check:")
    if not running:
        st.caption(f"Page search only. For written answers, start Ollama and run: ollama pull {ollama.CHAT}")

asked_here = None
start = st.empty()
if not turns:
    with start.container(key="start"):
        st.html(f'<div class="mark">{LOGO}</div>')
        st.title("What can I help you fix?", anchor=False)
        st.markdown("Ask a question, describe a fault, or add a photo. Every answer comes with its page in the manual.")
        columns = st.columns(2)
        for i, (example, icon) in enumerate(examples(library, chosen)):
            if columns[i % 2].button(example, icon=icon, key=f"example-{i}", width="stretch"):
                asked_here = example
for number, turn in enumerate(turns):
    if number == len(turns) - 2:
        st.html('<div id="latest" style="scroll-margin-top:80px"></div>')
    with st.container(key=f"asked-{number}") if turn["role"] == "user" else st.chat_message("assistant", avatar=MARK):
        show(turn, library, number)
if turns and st.session_state.pop("scroll", False):      # bring the newest question and its answer into view
    st.iframe("""<script>let n = 0; const go = setInterval(() => {
      const mark = window.parent.document.getElementById("latest");
      if (mark) mark.scrollIntoView({block: "start"});
      if (++n > 6) clearInterval(go);
    }, 250);</script>""", height=1)

sent = st.chat_input("Ask about a machine, or add a photo", accept_file=True, file_type=["png", "jpg", "jpeg"])
if sent or asked_here:
    text = sent.text if sent else asked_here
    picture = sent.files[0].getvalue() if sent and sent.files else None
    asked = {"role": "user", "text": text, "photo": picture}
    start.empty()
    with st.container(key="asked-now"):
        show(asked, library)
    with st.chat_message("assistant", avatar=MARK), st.spinner("Looking in the manuals"):
        same = match.find(picture, library, INDEX) if picture else None      # is it a figure of the manuals?
        seen = photo.read(picture, text, use_model) if picture and not same else ""
        result = answer(text, library, chosen, mode, use_model, seen, same)
    turns += [asked, {"role": "assistant", "result": result, "question": f"{text} {seen}".strip(), "seen": seen}]
    st.session_state["scroll"] = True
    st.rerun()
