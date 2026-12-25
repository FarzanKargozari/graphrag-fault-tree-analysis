"""Read a photo that the user sends: its text with Tesseract, and what it shows with a vision model."""
import io
import shutil
import subprocess

from PIL import Image, ImageOps

from . import ollama


def prepare(data, longest=1600):
    """A PNG that is upright and not larger than needed."""
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    image.thumbnail((longest, longest))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def read_text(png):
    """The words on a screen or a label. Empty when Tesseract is not installed."""
    if not shutil.which("tesseract"):
        return ""
    done = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"], input=png, capture_output=True)
    return " ".join(w for w in done.stdout.decode("utf-8", "ignore").split() if any(c.isalnum() for c in w) and len(w) > 1)[:600]


def read(data, question="", use_model=True):
    """Everything that could be read from a photo, as one text."""
    png = prepare(data)
    parts = [read_text(png)]
    if use_model:
        try:
            parts.insert(0, ollama.describe_photo(png, question))
        except ollama.NotRunning:
            pass
    return " ".join(p for p in parts if p)
