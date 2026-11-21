import streamlit as st
import requests as rq
import pandas as pd

API_URL = "http://127.0.0.1:5000"

st.set_page_config(page_title="CCCare", layout="wide")

@st.cache_data(ttl=10)
def load_data():
    r = rq.get(f"{API_URL}/api/data", timeout=10)
    r.raise_for_status()
    payload = r.json()
    rows = payload["data"] if isinstance(payload, dict) else payload
    return pd.DataFrame(rows)

@st.cache_data(ttl=300)
def load_username():
    r = rq.get(f"{API_URL}/api/me", timeout=10)
    r.raise_for_status()
    return r.json()["name"]

try:
    name = load_username()
    df = load_data()
except rq.exceptions.RequestException as e:
    st.error(f"Could not reach the Flask API: {e}")
    st.stop()

st.title(f"{name}'s Table")

edited_df = st.data_editor(
    df,
    num_rows="dynamic",
    width="stretch",
    hide_index=True,
    key="editor",
)

col1, col2 = st.columns(2)

if col1.button("Save changes"):
    r = rq.post(f"{API_URL}/api/data/bulk",
                json=edited_df.to_dict("records"), timeout=10)
    if r.ok:
        st.cache_data.clear()
        st.success("Saved")
    else:
        st.error(f"Save failed: {r.status_code}")

if col2.button("Refresh"):
    st.cache_data.clear()
    st.rerun()