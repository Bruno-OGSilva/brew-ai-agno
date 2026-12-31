"""M1 hosting check: does Chroma run on Streamlit Community Cloud? Replaced by the chat in M5.

Uses made-up vectors, so it needs no API key and costs nothing.
"""

import platform
import sqlite3
import tempfile

import chromadb
import streamlit as st

DOCS = {"lager": [1.0, 0.0, 0.0], "stout": [0.0, 1.0, 0.0], "cider": [0.0, 0.0, 1.0]}


@st.cache_resource
def get_collection():
    client = chromadb.PersistentClient(path=tempfile.mkdtemp())
    collection = client.get_or_create_collection("check", embedding_function=None)
    collection.upsert(ids=list(DOCS), documents=list(DOCS), embeddings=list(DOCS.values()))
    return collection


st.set_page_config(page_title="Hosting check")
st.title("Hosting check")
st.write(f"Python {platform.python_version()}")
st.write(f"SQLite {sqlite3.sqlite_version}")
st.write(f"Chroma {chromadb.__version__}")

found = get_collection().query(query_embeddings=[[0.1, 0.9, 0.0]], n_results=1)["ids"][0]
if found == ["stout"]:
    st.success("Chroma search works")
else:
    st.error("Chroma search returned the wrong result")
