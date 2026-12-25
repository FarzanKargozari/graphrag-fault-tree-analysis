"""Read all manuals in a folder and save the search index: python -m manualchat.build data/manuals"""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from . import match, ollama, photo, reader, trees
from .index import Library

DEFAULT = "data/manualchat"


def read_one(out, file):
    pages, figures = reader.read(file, Path(out) / "figures")
    return pages, figures, trees.build(file)


def describe_figures(figures, out):
    """Add a description from the vision model to each figure. Finished ones are kept, so a stopped run can go on."""
    cache = Path(out) / "descriptions.json"
    known = json.loads(cache.read_text()) if cache.exists() else {}
    start, done = time.time(), 0
    for i, f in enumerate(figures, 1):
        if f.file not in known:
            known[f.file] = ollama.describe_figure(photo.prepare((Path(out) / "figures" / f.file).read_bytes(), 900), f.text[:150], f.caption)
            cache.write_text(json.dumps(known, ensure_ascii=False))
            done += 1
            left = (time.time() - start) / done * (len(figures) - i) / 60
            print(f"Described figure {i} of {len(figures)}, about {left:.0f} minutes left   ", end="\r", flush=True)
        f.description = known[f.file]
    print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", default="data/manuals", help="Folder with the PDF manuals")
    parser.add_argument("--out", default=DEFAULT)
    parser.add_argument("--no-embeddings", action="store_true", help="Use word search only")
    parser.add_argument("--describe", action="store_true", help="Describe each figure with the vision model (slow, better figure search)")
    parser.add_argument("--read-pictures", action="store_true", help="Keep the figures and their descriptions, and read the pages, tables, words in pictures and fault trees again")
    parser.add_argument("--embed-only", action="store_true", help="Keep the saved index and only add search by meaning")
    args = parser.parse_args()
    if args.read_pictures:
        library = Library.load(args.out)
        pages = []
        for f in sorted(Path(library.source).glob("*.pdf")):
            print(f"Reading {reader.document_name(f)}")
            pages += reader.read(f)[0]
        faults = [t for f in sorted(Path(library.source).glob("*.pdf")) for t in trees.build(f)]
        library = Library(pages, library.figures, faults, source=library.source)
        print(f"Words found in the pictures of {sum(bool(p.pictures) for p in library.pages)} pages")
        print(f"{len(faults)} fault trees. Adding search by meaning, this takes a few minutes")
        library.embed(ollama.embed)
        library.save(args.out)
        match.known(library, args.out)
        return
    if args.embed_only:
        library = Library.load(args.out)
        if args.describe:
            describe_figures(library.figures, args.out)
            library = Library(library.pages, library.figures, library.trees, source=library.source)
        library.embed(ollama.embed)
        library.save(args.out)
        return
    files = sorted(Path(args.folder).glob("*.pdf"))
    if not files:
        raise SystemExit(f"There are no PDF files in {args.folder}")
    pages, figures, faults = [], [], []
    with ProcessPoolExecutor() as pool:
        for file, (p, f, t) in zip(files, pool.map(partial(read_one, args.out), files)):
            pages, figures, faults = pages + p, figures + f, faults + t
            scans = sum(x.scanned for x in p)
            print(f"{reader.document_name(file)}: {len(p)} pages ({scans} scanned), {len(f)} figures, {len(t)} fault trees", flush=True)
    if args.describe:
        if not ollama.installed(ollama.VISION):
            raise SystemExit(f"Start Ollama and run: ollama pull {ollama.VISION}")
        describe_figures(figures, args.out)
    library = Library(pages, figures, faults, source=Path(args.folder).resolve())
    if not args.no_embeddings:
        if ollama.installed(ollama.EMBED):
            print(f"Embedding {len(library.passages)} passages, {len(figures)} figures and {len(faults)} fault trees with {ollama.EMBED}")
            library.embed(ollama.embed)
        else:
            print(f"Word search only. For search by meaning, start Ollama and run: ollama pull {ollama.EMBED}")
    library.save(args.out)
    match.known(library, args.out)
    print(f"Saved to {args.out}")


if __name__ == "__main__":
    main()
