# Maintenance Copilot

**Ask your machine manuals a question and get an answer that you can check.** Maintenance Copilot is a chat over PDF manuals of industrial machines. It gives written answers, figures and guided fault trees, each with its source page. It runs on your own computer with free models, so the manuals stay with you and no API key is needed.

![tests](https://github.com/FarzanKargozari/graphrag-fault-tree-analysis/actions/workflows/tests.yml/badge.svg)

[![Demo of the Maintenance Copilot](docs/media/demo.gif)](docs/media/demo.mp4)

<sub>Click for the full video (68 seconds, 1080p). It uses the sample manuals of this repository, for machines that do not exist. The answers come from qwen2.5 3B on a Mac with 8 GB of memory. The waiting time is cut.</sub>

## The problem

When a machine stops, the answer is usually somewhere in its manual. But a manual can have hundreds of pages, and finding the right one takes time:

- People describe what they see ("the product gets crushed"). The manual uses its own name for the fault ("Product Crashes").
- The answer is often in a drawing, a table or a scanned page, where a normal text search does not look.
- A general chatbot can answer without the manual, and it can make up a value or a step. On a machine, that is dangerous.
- Manuals are often confidential or under copyright, so sending them to an online service may not be allowed.

Maintenance Copilot started from an earlier team project that answered questions about such manuals with paid online models. The question behind this version was: **can free models on an ordinary laptop do the same job, and show where each answer comes from?**

## What it is good for

Picture a technician in front of a machine that has stopped, with a manual of hundreds of pages.

- **Less searching.** They ask in their own words and get the answer with its page, its figure and the safety warning.
- **Step-by-step fault finding.** For a fault, they go through the causes in the manual one by one until the problem is solved.
- **Answers that can be checked.** The source page is one click away, and the app says so when the manuals do not hold the answer.
- **Private and free to run.** The manuals and the questions stay on the computer, and there is no API bill. This suits a plant that does not want its documents to leave the building.

## What it does

| You send | You get |
|---|---|
| A question | A short answer, the figure on that page, and the page itself |
| A fault, such as "the pump is leaking at the shaft" | The causes and steps from the manual, checked one by one |
| "Show me the tool changer" | The figure, its caption and its page |
| A photo of a screen or a part | The same figure in the manual, when there is one |
| Something that is not in the manuals | "I could not find this in the manuals" |

<p>
<img src="docs/media/answer.png" width="49%" alt="A written answer with a safety note and the figure of the coolant system">
<img src="docs/media/fault-tree.png" width="49%" alt="A guided fault tree, solved at the second cause">
</p>

## Try it

You need Python 3.10 or newer, [Ollama](https://ollama.com/download), and Tesseract if your manuals are scanned.

```bash
git clone https://github.com/FarzanKargozari/graphrag-fault-tree-analysis && cd graphrag-fault-tree-analysis
pip install -r requirements.txt
export PYTHONPATH=src CHAT_MODEL=qwen2.5:3b            # with 16 GB of memory or more, use qwen2.5:7b

ollama pull qwen2.5:3b && ollama pull nomic-embed-text
python -m manualchat.rerank && python -m manualchat.guard   # two small models, about 0.7 GB together
python -m manualchat.build data/sample/manuals              # or a folder with your own PDF files
streamlit run src/manualchat/app.py
```

On a Mac, put your PDF files in `data/manuals`, then double-click `mac/run.command` and `mac/get-models.command`. Without Ollama the app still finds pages, figures and fault trees, but it does not write answers.

## How it works

```mermaid
flowchart LR
    subgraph build["Build once"]
        PDF["PDF manuals"] --> READ["Read text, tables, figures<br/>PyMuPDF, Tesseract"]
        READ --> TREES["Fault trees from<br/>troubleshooting tables"]
        READ --> INDEX["Index<br/>BM25 + nomic-embed-text"]
    end
    subgraph ask["Every question"]
        Q["Question or photo"] --> SEARCH["Search and rerank<br/>rank fusion, bge-reranker-v2-m3"]
        SEARCH --> TYPE{"Type of<br/>answer"}
        TYPE --> TEXT["Written answer<br/>qwen2.5"]
        TYPE --> FIG["Figure"]
        TYPE --> TREE["Guided fault tree"]
        TEXT --> GUARD["Guard<br/>every sentence against its page"]
        GUARD --> OUT["Answer, page, safety note"]
        FIG --> OUT
        TREE --> OUT
    end
    INDEX -.-> SEARCH
    TREES -.-> TREE
```

### Why it is built this way

| Problem | What the program does |
|---|---|
| A small model invents causes and steps | It does not write the fault trees. They come from the tables of the manual, and each cause and step keeps its page number |
| A small model adds things that the page does not say | A guard (nli-deberta-v3-xsmall) compares each sentence with its page, and marks it or leaves it out |
| People use other words than the manual | Search by words and by meaning, then a reranker reads the best pages again |
| The answer is in a picture or a scan | Figures are found by their caption and page, Tesseract reads the words in pictures, and a photo is matched with the figures |
| A safety warning gets lost in a summary | Warnings are copied from the page in the words of the manual, and stand above the answer: DANGER in red, WARNING in orange, CAUTION in yellow |
| Rules made for one manual fail on the next | The code holds no titles, page numbers or fault codes of the manuals that it was tested on |

## Results

Measured on five real manuals (513 pages) with qwen2.5 3B on a Mac with 8 GB of memory. An answer counts when it has the right type and points to the right page.

| Setup | Text | Figure | Fault | Not in the manuals | All |
|---|---|---|---|---|---|
| Word search only | 36/42 | 18/22 | 16/27 | 10/11 | 80/102 |
| With both models, first version | 35/42 | 19/22 | 19/27 | 11/11 | 84/102 |
| **Now** | **39/42** | **21/22** | **24/27** | **11/11** | **95/102 (93%)** |

| Other checks | Result |
|---|---|
| Written answers that hold the expected fact | 36/40 |
| Fault tree nodes whose words are on their source page | 1,310/1,317 |
| Guard on a manual that was not used to build it | 9 of 9 true sentences kept, 8 of 8 made-up ones caught |
| Time for one answer | 11 s on average, 36 s at most |

**How to read these numbers.** The program was tuned on these 102 questions, so 93% is optimistic. A harder test used 30 questions about figures that were not used to build it. At the first try it got 18 of 30 when told to show a figure, and 6 of 30 when it chose the type of answer itself. An earlier system with GPT-5.2 and OpenAI embeddings got 26 of 30. [All results, with the later improvements](docs/HOW_IT_WORKS.md#results).

### Known limits

- It can read a value from the wrong row of a table. Check numbers on the source page before you work on a machine.
- The guard also marks correct sentences (21 of 76 written answers have a mark), so a mark means "check this".
- A safety note can include some of the text that follows it on the page.
- Each question stands alone. The app does not remember the one before.

## Repository layout

```
src/manualchat/    reading, search, fault trees, guard, evaluation and the Streamlit app
data/sample/       two sample manuals of machines that do not exist
eval/              sample questions for the evaluation
notebooks/         the pipeline, step by step
docs/              how it works in detail, demo video
mac/               start and update files for a Mac, by double-click
scripts/           makes the sample manuals
tests/             38 tests, no models needed
```

**Built with** Python, Streamlit, Ollama (qwen2.5, nomic-embed-text, qwen2.5vl), bge-reranker-v2-m3 and nli-deberta-v3-xsmall (ONNX), PyMuPDF, Tesseract and OpenCV.

More: [how it works in detail](docs/HOW_IT_WORKS.md) · [notebook](notebooks/pipeline.ipynb) · [sample questions](eval/sample_questions.jsonl)

## About the data

The real manuals are copyrighted, so they are not in this repository, and neither are their text, figures or test questions. The two sample manuals are invented and made by [`scripts/make_sample_manuals.py`](scripts/make_sample_manuals.py).

## Author and licence

Built by **Farzaneh Kargozari**. Apache-2.0, see [LICENSE](LICENSE). The idea comes from an earlier team project. This version is a new implementation with other models.
