"""Tests on small manuals that are written here, with a stand-in for Ollama. No real manual and no model is needed."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import cv2
import numpy as np
import pymupdf
import pytest

from manualchat import guard, look, match, ollama, reader, rerank, trees, treeview
from manualchat.answer import NOT_FOUND, Answer, answer, caption_match, cite, route, tree_behind, with_neighbours
from manualchat.evaluate import passed, shown_first, tree_support
from manualchat.index import Library, Passage, fuse, tokens
from manualchat.reader import short_name

ROWS = [("Fault", "Cause", "Action"),
        ("Pump is noisy", "1. Air in the line\n2. Worn bearing", "1. Bleed the line\n2. Replace the bearing"),
        ("Belt slips", "1. Low tension", "1. Tighten to 45 Nm")]


def add_text(page, lines, top=70):
    for i, (text, size) in enumerate(lines):
        page.insert_text((60, top + 28 * i), text, fontsize=size)


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    folder = tmp_path_factory.mktemp("manuals")
    pdf = pymupdf.open()
    add_text(pdf.new_page(), [("Zephyr Pump Handbook", 24), ("This handbook covers the Zephyr pump for workshop use.", 11)])
    add_text(pdf.new_page(), [("1. Technical data", 18), ("The Zephyr pump runs at 1450 rpm and needs 230 V.", 11),
                              ("Change the oil every 500 hours. The tank holds 12 litres of oil.", 11)])
    page = pdf.new_page()
    add_text(page, [("2. Hydraulic layout", 18), ("The valve block sits above the tank and feeds both lines.", 11)])
    page.draw_rect((100, 200, 400, 420), color=(0, 0, 0), fill=(0.8, 0.9, 1))
    page.insert_text((150, 445), "Figure 3 Valve block", fontsize=11)
    page = pdf.new_page()
    add_text(page, [("3. Troubleshooting", 18)])
    for r, row in enumerate(ROWS):
        for c, cell in enumerate(row):
            box = pymupdf.Rect(60 + 160 * c, 120 + 60 * r, 220 + 160 * c, 180 + 60 * r)
            page.draw_rect(box)
            page.insert_textbox(box + (4, 6, -4, -4), cell, fontsize=10)
    file = folder / "Zephyr Pump Handbook (1).pdf"
    pdf.save(file)
    pages, figures = reader.read(file, folder / "figures")
    return Library(pages, figures, trees.build(file), source=folder)


@pytest.fixture(autouse=True)
def no_reranker(monkeypatch):
    monkeypatch.setattr(rerank, "load", lambda download=False: None)


@pytest.fixture
def model(monkeypatch):
    """A small server that answers like Ollama. `model.reply` is the next chat answer."""
    class Handler(BaseHTTPRequestHandler):
        reply, asked = "", []

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Handler.asked.append(body)
            out = {"message": {"content": Handler.reply}} if self.path == "/api/chat" else {
                "embeddings": [[1.0 + t.count("oil"), 1.0 + t.count("valve")] for t in body["input"]]}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(out).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(ollama, "URL", f"http://127.0.0.1:{server.server_port}")
    Handler.asked = []
    yield Handler
    server.shutdown()


@pytest.fixture
def no_model(monkeypatch):
    monkeypatch.setattr(ollama, "URL", "http://127.0.0.1:9")


def test_reader_finds_pages_headings_and_the_captioned_figure(library):
    assert library.documents == ["Zephyr Pump Handbook"]
    assert "Technical data" in library.pages[1].heading
    assert [(f.page, f.caption) for f in library.figures if "Valve" in f.caption] == [(3, "Figure 3 Valve block")]


def test_table_becomes_trees_with_matching_actions(library):
    assert [t.title for t in library.trees] == ["Pump is noisy", "Belt slips"]
    causes = library.trees[0].root.children
    assert [(c.title, c.children[0].title) for c in causes] == [("Air in the line", "Bleed the line"), ("Worn bearing", "Replace the bearing")]
    assert tree_support(library) == (8, [])


@pytest.mark.parametrize("question, kind", [
    ("Show me the valve block", "figure"), ("Where is the valve block?", "figure"),
    ("The pump is noisy", "fault"), ("How often do I change the oil?", "text")])
def test_question_type(library, question, kind):
    assert route(question, library) == kind


def test_works_without_a_model(library, no_model):
    result = answer("How often do I change the oil?", library)
    assert (result.kind, result.sources[0].page, result.by_model) == ("text", 2, False)
    assert answer("Show me the valve block", library).figure.page == 3
    assert answer("The belt slips", library).tree.title == "Belt slips"
    assert answer("Who won the football match?", library).text == NOT_FOUND


def test_app_finds_the_source_even_when_the_model_names_a_wrong_one(library, model):
    model.reply = "Change the oil every 500 hours [4]."
    result = answer("How often do I change the oil?", library)
    assert result.by_model and result.warning == "" and [s.page for s in result.sources] == [2]
    assert result.text == "Change the oil every 500 hours. [1]"
    assert "every 500 hours" in model.asked[-1]["messages"][1]["content"]


def test_each_line_gets_its_own_source(library):
    text, used, warning = cite("The pump needs 230 V.\nThe valve block feeds both lines.", "", library.passages)
    assert text == "The pump needs 230 V. [1]\nThe valve block feeds both lines. [2]"
    assert [s.page for s in used] == [2, 3] and not warning


def test_invented_number_gives_a_warning(library):
    assert "No page clearly" in cite("Change the oil every 900 hours.", "", library.passages)[2]
    assert cite("The tank holds twelve litres of oil.", "", library.passages)[2] == ""


def test_an_answer_without_words_is_not_shown(library, model):
    model.reply = "[1]"
    assert answer("How often do I change the oil?", library).by_model is False


def test_a_symptom_finds_its_fault_by_meaning_unless_a_page_is_much_closer(library):
    """Vectors by hand: the statement points at the second fault. Then a page of the manual lies clearly closer."""
    a, b, between = np.array([1.0, 0.0]), np.array([0.0, 1.0]), np.array([0.6, 0.8])
    library.vectors = {"trees": np.array([a, b]), "passages": np.array([a] * len(library.passages)), "figures": np.empty((0, 2))}
    try:
        assert library.fault_by_meaning("no grip", None, between).title == "Belt slips"
        library.vectors["passages"][1] = between
        assert library.fault_by_meaning("no grip", None, between) is None
        assert library.fault_by_meaning("no grip", None, np.array([-1.0, 0.0])) is None
    finally:
        library.vectors = {}


def test_clear_caption_needs_no_model(library, model):
    assert caption_match("Show me the valve block", "Figure 3 Valve block") == 1
    assert caption_match("Show me the valve block", "Valve block and spare parts for shipping") < 0.6
    model.reply = "2"
    assert answer("Show me the valve block", library).figure.page == 3 and not model.asked


def test_a_written_answer_about_a_fault_opens_its_tree(library):
    page = [p for p in library.passages if p.page == 4]
    found = tree_behind(Answer("text", "The belt slips because of low tension.", page, by_model=True), library)
    assert found.title == "Belt slips"
    assert tree_behind(Answer("text", "The pump runs at 1450 rpm.", library.passages[1:2], by_model=True), library) is None


def test_other_close_faults_are_offered(library, no_model):
    assert [t.title for t in answer("The belt slips and the pump is noisy", library).others] in (["Belt slips"], ["Pump is noisy"])


def test_text_answer_comes_with_the_figure_of_its_page(library, model):
    model.reply = "The valve block sits above the tank."
    result = answer("Which part feeds both lines above the tank?", library)
    assert result.kind == "text" and result.figure.page == 3 and result.sources[0].page == 3
    model.reply = "The oil changes every 500 hours."
    assert answer("How often do I change the oil?", library).figure is None


def test_reranker_decides_between_the_pages_found(library, model, monkeypatch):
    """A stand-in that likes one word. The page with that word comes first in a written answer, and its figure is shown."""
    class Reader:
        def rerank(self, question, pages, batch_size):
            return [float("both lines" in p) for p in pages]

    library.embed(ollama.embed)
    monkeypatch.setattr(rerank, "load", lambda download=False: Reader())
    try:
        model.reply = "It feeds both lines."
        answer("How often do I change the oil?", library)
        assert "] Zephyr Pump Handbook, page 3." in model.asked[-1]["messages"][1]["content"]
        model.asked.clear()
        assert answer("Show me the block above the tank", library).figure.page == 3
        assert all("messages" not in body for body in model.asked)
    finally:
        library.vectors = {}


def test_vision_model_decides_only_between_close_pages(library, monkeypatch):
    name, seen = library.documents[0], []

    def yes_or_no(prompt, image):
        seen.append(image)
        return (0.1, 0.9) if len(seen) == 1 else (0.9, 0.1)

    monkeypatch.setattr(ollama, "yes_or_no", yes_or_no)
    assert look.decide("q", {(name, 2): 5.0, (name, 3): 1.0}, library.source) == (name, 2) and not seen
    assert look.decide("q", {(name, 2): 5.0, (name, 3): 4.5}, "") == (name, 2) and not seen
    assert look.decide("q", {(name, 2): 5.0, (name, 3): 4.5}, library.source) == (name, 3)
    assert len(seen) == 2 and seen[0].startswith(b"\x89PNG")


def test_a_sentence_without_a_source_is_marked(library):
    text, used, warning = cite("The pump needs 230 V. Ignoring this will destroy your workshop floor tomorrow.", "", library.passages)
    assert text == "The pump needs 230 V. [1] Ignoring this will destroy your workshop floor tomorrow. ⚠" and "⚠" in warning
    assert cite("1. The pump needs 230 V.\n2. The valve block feeds both lines, as shown on page 98.", "", library.passages)[0] == (
        "1. The pump needs 230 V. [1]\n2. The valve block feeds both lines. [2]")


def test_layout_words_are_found_by_themselves(tmp_path):
    """A guide with one page for each cause. The menu lines on every page are not known to the program, and must not enter the tree."""
    pdf = pymupdf.open()
    for title, cause, step in (("Motor hot", "The motor of the mixer is too hot.", ""), ("Motor hot", "Fan is blocked", "Remove the dust from the fan of the motor."),
                               ("Motor hot", "Load is too high", "Take some of the load off the mixer."), ("Belt torn", "The belt of the mixer is torn.", ""),
                               ("Belt torn", "Belt is too old", "Put a new belt on both of the wheels.")):
        page = pdf.new_page(width=800, height=500)
        page.insert_text((20, 30), "Return to the zebra menu", fontsize=12)
        page.insert_text((200, 30), "ALARM CODE", fontsize=12)
        page.insert_text((200, 50), "00A1" if title == "Motor hot" else "00B2", fontsize=12)
        page.insert_text((330, 40), title, fontsize=16)
        page.insert_text((60, 150), cause, fontsize=18)
        page.insert_text((60, 220), step, fontsize=11)
        page.insert_text((60, 420), "Touch here for the zebra help pages", fontsize=11)
    pdf.save(tmp_path / "Mixer.pdf")
    found = trees.build(tmp_path / "Mixer.pdf")
    assert [t.title for t in found] == ["00A1 Motor hot", "00B2 Belt torn"]
    assert [(c.title, [s.title for s in c.children]) for c in found[0].root.children] == [
        ("Fan is blocked", ["Remove the dust from the fan of the motor."]), ("Load is too high", ["Take some of the load off the mixer."])]


def test_short_name():
    assert short_name("06 Pump Guide Rev11072025") == "Pump Guide" and short_name("Mixer 10-16 Manual 06.25") == "Mixer 10-16 Manual"
    assert short_name("Robot Manual en") == "Robot Manual"


def test_words_inside_a_picture_are_found(library):
    pages = [reader.Page("Doc", 1, "Press the button to open the menu.", "Purge", pictures="Current Volume, 0.0 cm3"), reader.Page("Doc", 2, "Oil the pump.", "Oil")]
    found = Library(pages, [], []).search("What is the current volume?")
    assert found[0].page == 1 and "Current Volume" in found[0].text


def test_a_picture_from_the_manual_is_recognised(library, tmp_path):
    """A cropped, smaller and slightly turned copy of a figure is found. A picture of noise is not."""
    rng = np.random.default_rng(0)
    (tmp_path / "figures").mkdir()
    figures = []
    for n in range(3):
        image = np.full((600, 800, 3), 255, np.uint8)
        for _ in range(60):
            a, b = rng.integers(0, 600, 2), rng.integers(0, 600, 2)
            cv2.rectangle(image, tuple(map(int, a)), tuple(map(int, b)), tuple(map(int, rng.integers(0, 200, 3))), 2)
        cv2.imwrite(str(tmp_path / "figures" / f"{n}.jpg"), image)
        figures.append(reader.Figure("Doc", n + 1, f"{n}.jpg", f"Drawing {n}", ""))
    small = Library([], figures, [])
    turn = cv2.getRotationMatrix2D((300, 250), 6, 0.8)
    photo = cv2.warpAffine(cv2.imread(str(tmp_path / "figures" / "1.jpg")), turn, (600, 480))
    assert match.find(cv2.imencode(".png", photo)[1].tobytes(), small, tmp_path) is figures[1]
    assert (tmp_path / "details.npz").exists()
    noise = rng.integers(0, 255, (400, 400, 3)).astype(np.uint8)
    assert match.find(cv2.imencode(".png", noise)[1].tobytes(), small, tmp_path) is None
    result = answer("What is this part?", small, match=figures[1])
    assert result.kind == "figure" and result.figure.page == 2


def test_question_about_a_known_picture(library, no_model):
    """A question about something in the picture gets a written answer, and the page of the picture is its first source."""
    figure = library.figures[0]
    result = answer("What is the valve in this picture?", library, match=figure)
    assert result.kind == "text" and result.figure is figure and result.sources[0].page == figure.page


def test_text_from_a_photo_is_part_of_the_search(library, no_model):
    assert answer("", library, photo="PUMP IS NOISY").tree.title == "Pump is noisy"


def test_index_with_vectors_survives_saving(library, model, tmp_path):
    library.embed(ollama.embed)
    library.save(tmp_path)
    copy = Library.load(tmp_path)
    library.vectors = {}
    assert set(copy.vectors) == {"passages", "figures", "trees"}
    assert np.allclose(np.linalg.norm(copy.vectors["passages"], axis=1), 1)
    assert copy.trees == library.trees and copy.pages == library.pages
    assert copy.search("oil", query_vector=ollama.embed(["oil"], "query")[0])[0].page == 2


def test_tree_page_cannot_run_text_from_a_manual(library):
    tree = trees.Tree("Doc", "", trees.Node("</script><b>x", 1, [trees.Node("a", 1)]))
    assert "</script><b>" not in treeview.page(tree, "x", library)


def test_scoring_needs_the_right_kind_and_page(library, no_model):
    item = {"question": "Show me the valve block", "kind": "figure", "document": "Zephyr Pump Handbook", "pages": [3]}
    result = answer(item["question"], library)
    assert shown_first(item, result) and not shown_first(item | {"pages": [2]}, result) and not shown_first(item | {"kind": "none"}, result)
    assert passed(item, result) and not passed(item | {"pages": [2]}, result) and not passed(item | {"kind": "text"}, result)


def test_small_parts():
    assert tokens("The slideways are lubricated slowly") == tokens("slideway lubricate slow")
    assert fuse([["a", "b"], ["b", "c"]])[0] == "b"


def test_safety_warnings_are_found_in_a_page():
    page = ("Changing the belt\nWARNING\nThe wheel can start by itself. Keep your hands away\nfrom the belt.\n\n1. Turn off the power before you open the cover.\n"
            "2. Remove the old belt.\nCAUTION\nIndicates a risk of damage to the machine.\n\nBelt low warning lamp")
    assert guard.warnings(page) == ["WARNING: The wheel can start by itself. Keep your hands away from the belt.", "Turn off the power before you open the cover."]


def test_made_up_reasons_are_marked():
    """Two facts of a page joined by a reason that the page does not give."""
    page = Passage("Doc", 1, "Spindle", "The spindle stops at the first position.\nThe door must be closed.\nThe lamp is red because the oil is low.")
    assert "\u26a0" in cite("The spindle stops at the first position because the door must be closed.", "", [page])[0]
    assert "\u26a0" not in cite("The lamp is red because the oil is low.", "", [page])[0]


def test_answer_check_leaves_out_what_the_page_does_not_say(monkeypatch):
    page = Passage("Doc", 1, "Pump", "The pump needs 230 V.\nThe valve block feeds both lines.")
    monkeypatch.setattr(guard, "follows", lambda sentence, text, question="": 0.02 if "robot" in sentence else 0.9)
    text, _, warning = cite("The pump needs 230 V. The robot arm feeds both lines of the pump.", "", [page])
    assert text.strip() == "The pump needs 230 V. [1]" and warning.startswith("1 sentence was left out")
    assert cite("1. The pump needs 230 V.\n2. Check the robot valve block lines.", "", [page])[0].count("\u26a0") == 1      # a step keeps its place
    assert cite("The robot arm feeds both lines of the pump.", "", [page])[0] == ""


def test_how_many_and_where_wants_words(library):
    assert route("How many valve blocks are there and where are they?", library) == "text" and route("Where is the valve block?", library) == "figure"
    assert route("What does the display of the pump show at the start?", library) == "text" and route("Can you show me the valve block?", library) == "figure"


def test_saying_that_the_manual_is_silent_is_not_marked():
    page = Passage("Doc", 1, "Care", "Only trained people may repair the pump.")
    assert "\u26a0" not in cite("The manual does not say how to fix it, only that only trained people may repair the pump.", "", [page])[0]


def test_colour_of_a_warning_follows_the_manual():
    assert [guard.level(x) for x in ("DANGER: High voltage.", "CAUTION: The lid is hot.", "Turn off the power before you start.")] == ["DANGER", "CAUTION", "WARNING"]


def test_model_reads_across_the_edge_of_a_page():
    pages = [reader.Page("Doc", 1, "Care", "The pump needs a fuse of ten ampere."), reader.Page("Doc", 2, "Care", "Fuse data: glass, fast."),
             reader.Page("Doc", 3, "Care", "Clean the filter."), reader.Page("Other", 1, "Start", "Press the button.")]
    small = Library(pages, [], [])
    assert [p.page for p in with_neighbours([small.passages[1]], small)] == [1, 2, 3]
    assert [p.document for p in with_neighbours([small.passages[3]], small)] == ["Other"]


def test_source_is_the_page_that_says_it(monkeypatch):
    """Two pages hold the same words and numbers. The answer check decides between them."""
    first, second = Passage("Doc", 1, "Delays", "Feed delay: 0 to 900. Use 50 to 500 for the hopper."), Passage("Doc", 2, "Delays", "Hopper delay: use 0 to 500 for the feed.")
    monkeypatch.setattr(guard, "follows", lambda sentence, text, question="": 0.9 if "use 0 to 500" in text else 0.2)
    assert cite("The delay for the hopper is 0 to 500.", "", [first, second])[1] == [second]


def test_table_is_read_row_by_row(tmp_path):
    pdf = pymupdf.open()
    page = pdf.new_page()
    cells = [("Part", "Bolt", "Torque"), ("Lid", "M4", "2 Nm"), ("Motor", "M8", "9 Nm")]
    for y in range(4):
        page.draw_line((50, 100 + 30 * y), (350, 100 + 30 * y))
    for x in range(4):
        page.draw_line((50 + 100 * x, 100), (50 + 100 * x, 190))
    for x in range(3):                                 # column by column, as some programs write a table
        for y in range(3):
            page.insert_text((55 + 100 * x, 120 + 30 * y), cells[y][x])
    page.insert_text((50, 230), "Check the torque again after one day.")
    pdf.save(tmp_path / "Bolts.pdf")
    text = reader.read(tmp_path / "Bolts.pdf")[0][0].text
    assert "Part: Motor | Bolt: M8 | Torque: 9 Nm" in text and text.endswith("Check the torque again after one day.")
