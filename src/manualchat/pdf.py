"""Pictures of manual pages for the app."""
from pathlib import Path

import pymupdf
import streamlit as st

from .reader import document_name


@st.cache_data
def files(source):
    return {document_name(f): str(f) for f in Path(source).glob("*.pdf")} if source else {}


@st.cache_data(max_entries=100)
def page_image(file, number):
    with pymupdf.open(file) as pdf:
        return pdf[number - 1].get_pixmap(dpi=110).tobytes("png")
