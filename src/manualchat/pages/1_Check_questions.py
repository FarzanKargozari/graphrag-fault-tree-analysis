"""A person compares each test question with the page of the manual. The verdicts are saved in data/results/review.json."""
import json
import os
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from manualchat.build import DEFAULT  # noqa: E402
from manualchat.index import Library  # noqa: E402
from manualchat.pdf import files, page_image  # noqa: E402

INDEX, SAVED = Path(os.getenv("MANUAL_INDEX", DEFAULT)), Path("data/results/review.json")
KIND = {"text": "a written answer", "figure": "the figure on this page", "fault": "the fault tree that starts on this page"}


@st.cache_resource
def load(folder, changed):
    return Library.load(folder)


def save(item, verdict):
    review[item["question"]] = {"verdict": verdict, "note": st.session_state.get("note", "")}
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    SAVED.write_text(json.dumps(review, indent=2, ensure_ascii=False))
    st.session_state["note"] = ""


st.set_page_config(page_title="Check the questions", page_icon="✅", layout="wide")
library = load(str(INDEX), (INDEX / "library.json").stat().st_mtime)
review = json.loads(SAVED.read_text()) if SAVED.exists() else {}
items = [json.loads(line) for file in sorted(Path("eval/manualchat").glob("*.jsonl"))
         for line in file.read_text().splitlines() if line.strip()]
items = [i for i in items if i["kind"] != "none"]
left = [i for i in items if i["question"] not in review]

st.page_link("app.py", label="Back to the chat", icon=":material/arrow_back:")
st.title("Check the questions")
st.progress(1 - len(left) / len(items), f"{len(items) - len(left)} of {len(items)} checked")
if not left:
    st.success("All questions are checked. Thank you!")
    st.stop()
item = left[0]
question, page = st.columns([2, 3], gap="large")
with question:
    st.subheader(item["question"])
    st.markdown(f"**Expected:** {KIND[item['kind']]}")
    if item["facts"]:
        st.markdown("**The answer must contain:** " + ", ".join(f"`{f}`" for f in item["facts"]))
    trees = [t for t in library.trees if t.document == item["document"] and t.root.page in item["pages"]] if item["kind"] == "fault" else []
    if trees:
        st.markdown("**Faults that start on this page:**\n" + "\n".join(f"- {t.title}" for t in trees))
    st.markdown(f"**Manual:** {item['document']}, page {', '.join(map(str, item['pages']))}")
    st.markdown("Does this page really answer the question?")
    yes, no, unsure = st.columns(3)
    yes.button("Correct", type="primary", on_click=save, args=(item, "correct"), width="stretch")
    no.button("Wrong", on_click=save, args=(item, "wrong"), width="stretch")
    unsure.button("Not sure", on_click=save, args=(item, "unsure"), width="stretch")
    st.text_input("Note, if something is wrong", key="note")
with page:
    file = files(library.source).get(item["document"])
    for number in item["pages"][:3]:
        if file:
            st.image(page_image(file, number), caption=f"Page {number}")
