"""Prompts aligned with the official dots.mocr documentation.

Source: https://huggingface.co/rednote-hilab/dots.mocr

The DOTS_LAYOUT_FULL_EN prompt is preserved VERBATIM from the upstream docs.
Adding instruction overrides (e.g. "English only") was observed to confuse the
model and degrade quality. CJK garbage cleanup happens AFTER OCR via
gfta.ocr.lang_filter, not in the prompt itself.
"""

# Verbatim from rednote-hilab official docs and inference code.
DOTS_LAYOUT_FULL_EN = """Please output the layout information from the PDF image, including each layout element's bbox, its category, and the corresponding text content within the bbox.

1. Bbox format: [x1, y1, x2, y2]

2. Layout Categories: The possible categories are ['Caption', 'Footnote', 'Formula', 'List-item', 'Page-footer', 'Page-header', 'Picture', 'Section-header', 'Table', 'Text', 'Title'].

3. Text Extraction & Formatting Rules:
    - Picture: For the 'Picture' category, the text field should be omitted.
    - Formula: Format its text as LaTeX.
    - Table: Format its text as HTML.
    - All Others (Text, Title, etc.): Format their text as Markdown.

4. Constraints:
    - The output text must be the original text from the image, with no translation.
    - All layout elements must be sorted according to human reading order.

5. Final Output: The entire output must be a single JSON object.
"""

# Official "OCR-only" prompt
DOTS_OCR_ONLY = "Extract the text content from this image. Preserve the original language and reading order. Format formulas as LaTeX and tables as HTML. Return only the text."

# These are kept for backwards-compat — no longer used directly (we do two-stage).
IMAGE_CLASSIFY_CAPTION = "(deprecated — see image_classify.py two-stage)"
RECONCILER_SYSTEM = "(deprecated — see reconciler.py per-region merge)"
RECONCILER_USER_TEMPLATE = "(deprecated)"
