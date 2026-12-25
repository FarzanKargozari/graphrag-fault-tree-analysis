# Maintenance Copilot

A chat over PDF machine manuals that runs on your own computer. It answers in three ways:

- **A question** gets a written answer with the source pages, and the figure on that page when there is one.
- **"Show me ..."** gets the figure, with its page and caption.
- **A fault** gets a tree of causes and steps that you can open and tick off.

You can also send a photo of a screen or a part. When it is a figure of a manual, the app recognises it by comparing the pictures (SIFT). When the manuals do not hold the answer, it says so.

## Run it

```bash
pip install -r requirements-manualchat.txt
brew install tesseract ollama            # Tesseract is for scanned manuals
ollama serve                             # leave this running, use a second terminal below
ollama pull qwen2.5:7b && ollama pull nomic-embed-text && ollama pull qwen2.5vl:7b

export PYTHONPATH=src
python -m manualchat.rerank              # downloads the reranker once, 0.6 GB
python -m manualchat.build data/manuals  # put your PDF files in data/manuals, or use data/sample/manuals
streamlit run src/manualchat/app.py
```

Without Ollama the app still finds pages, figures and fault trees, but it does not write answers. On a computer with 8 GB of memory, the start scripts choose smaller models by themselves.

On a Mac you can double-click `run.command` to start. Run `get-models.command` once after that to download the models.

## How it works

1. **Read.** PyMuPDF reads text, headings, tables and figures. Tesseract reads scanned pages, and the words inside pictures, such as a screen of the machine.
2. **Build fault trees.** They come from troubleshooting tables and from pages with a fault code. No language model writes them, and each node keeps its page number.
3. **Index.** Word search (BM25) and, with Ollama, search by meaning. The two rankings are merged.
4. **Rerank.** A small model (bge-reranker-v2-m3) reads the question together with each of the best 10 to 20 pages and puts the best one first. It is optional.
5. **Choose the type of answer.** Rules decide first. With embeddings, a statement such as "the date print is blurry" opens the closest fault tree, unless a page of the manuals is clearly closer. A figure is chosen by the score of its page and by its caption. When two or three pages are close, the vision model looks at the pages and decides. Without the reranker, the language model decides when no caption is clear.
6. **Answer.** The model sees only the pages found. The app finds the page behind each line itself, marks each sentence that no page backs, and warns when no page backs the answer.
7. **Guard.** Safety warnings on the pages used, such as WARNING, CAUTION or an order to cut the power, stand above the answer in the words of the manual. A small language-inference model (nli-deberta-v3-xsmall) then checks whether each sentence follows from its page. A sentence that does not follow gets a mark or is left out, and a step of a list always keeps its place. A reason that the page does not give is marked too. The guard lowers the risk of a wrong answer, it does not remove it. On 17 sentences about a manual that was not used to build it, it kept all 9 true ones and caught the 8 made-up ones.

The orange colour in a fault tree shows how close a cause is to the words of the question. It is not a probability.

## Results

An answer counts when it has the right type and points to the right page. All runs used qwen2.5:3b and nomic-embed-text on a Mac with 8 GB of memory.

**Final test, on questions that were not used to build the program.** These are 30 questions about figures in two manuals, from the earlier team project. They were run once, after the program was fixed.

| System | Right page |
|---|---|
| Earlier version with GPT-5.2 and OpenAI embeddings | 26/30 |
| This version, told to show a figure | 18/30 |
| This version, choosing the type of answer itself | 6/30 |

Most of these questions do not say "show me". The program then wrote a text answer, which the test counts as wrong even when its sources include the right page (12 of the 24 misses). The earlier version also had a description of every figure from a large vision model. This version did not have that at the time.

**The same 30 questions after more work.** The program was then tuned with these questions, so this is no longer a test on unseen questions.

| Added step, always told to show a figure | Right page |
|---|---|
| None (the final test above) | 18/30 |
| Reranker, descriptions of all figures | 24/30, calculated from saved scores |
| The vision model looks at close pages | 26/30 |

The 26/30 was measured before the words in pictures, the table reading and the guard were added. When the program chooses the type of answer itself, the right page comes first for 18 of these 30 questions, and 6 of 30 are answered with a figure.

Over all 132 questions, an answer now takes 11 seconds on average on this Mac, and 36 seconds at most.

**Development questions.** These 102 questions were used to tune the program, so the numbers are optimistic.

| Setup | Text | Figure | Fault | Not in the manuals | All |
|---|---|---|---|---|---|
| Word search only, before tuning with embeddings | 36/42 | 18/22 | 16/27 | 10/11 | 80/102 |
| With both models, first version | 35/42 | 19/22 | 19/27 | 11/11 | 84/102 |
| With both models, now | 39/42 | 21/22 | 24/27 | 11/11 | 95/102 |

- 1,310 of the 1,317 fault tree nodes have at least 95% of their words on the page they name. This checks the words, not the order of causes and steps.
- 36 of 40 written answers hold the expected fact. One of the wrong ones is a tightening torque, taken from the wrong row of a table. The guard marked it, but the number was wrong. Check values in the source page before you work on a machine.
- The guard marks 21 of 76 written answers. Many of those are correct, so a mark means "check this", not "this is wrong".
- Faults are the weakest part: people describe a symptom in other words than the manual ("the product gets crushed" for "Product Crashes").
- The questions were written from the manuals, not collected from technicians.

The page **Check questions** in the app shows each question next to its page, so that a person can confirm or correct it.

The questions are not in this repository, because they name the real manuals. To try the evaluation on the two sample manuals, run `python -m manualchat.evaluate eval/manualchat/sample_questions.jsonl --model`.

## Credits

The idea comes from an earlier team project. This version is a new implementation with other models. The manuals belong to their manufacturers and are not in this repository.
