import pandas as pd
import requests as rq
import streamlit as st

API_URL = "http://127.0.0.1:5001"

st.set_page_config(page_title="CCCare", layout="wide")

@st.cache_data(ttl=10)
def load_data():
    r = rq.get(f"{API_URL}/api/data", timeout=10)
    r.raise_for_status()
    payload = r.json()
    rows = payload["data"] if isinstance(payload, dict) else payload
    return pd.DataFrame(rows)


@st.cache_data(ttl=300)
def load_username(user_id):
    r = rq.get(f"{API_URL}/api/me", params={"user_id": user_id}, timeout=10)
    r.raise_for_status()
    return r.json()["name"]


# 1. Load users and let the person pick who they are
try:
    df = load_data()
except rq.exceptions.RequestException as e:
    st.error(f"Could not reach the Flask API: {e}")
    st.stop()

if df.empty:
    st.info("No users yet. Add a row in the table below and click Save changes.")
    name = "Default"
else:
    users = df.to_dict("records")
    choice = st.sidebar.selectbox(
        "Who are you?", users, format_func=lambda u: u["username"]
    )
    try:
        name = load_username(choice["id"])
    except rq.exceptions.RequestException as e:
        st.error(f"Could not load user: {e}")
        st.stop()

st.title(f"{name}'s Table")

# 2. Editable table
edited_df = st.data_editor(
    df,
    num_rows="dynamic",
    width="stretch",
    hide_index=True,
    key="editor",
)

col1, col2 = st.columns(2)

if col1.button("Save changes"):
    r = rq.post(
        f"{API_URL}/api/data/bulk",
        json=edited_df.to_dict("records"),
        timeout=10,
    )
    if r.ok:
        st.cache_data.clear()
        st.success("Saved")
    else:
        st.error(f"Save failed: {r.status_code}")

if col2.button("Refresh"):
    st.cache_data.clear()
    st.rerun()

# 3. CSV import

st.header("Import CSV")
kind = st.selectbox(
    "Which table?",
    ["participants", "doses", "appointments", "sessions", "resistance"],
)
uploaded = st.file_uploader("Choose a CSV file", type=["csv"], key=f"upload-{kind}")

if uploaded is not None:
    preview = pd.read_csv(uploaded)
    st.write(f"{len(preview)} rows found")
    st.dataframe(preview.head(20))

    if st.button("Import"):
        uploaded.seek(0)
        r = rq.post(
            f"{API_URL}/api/import/{kind}",
            files={"file": (uploaded.name, uploaded, "text/csv")},
            timeout=120,
        )
        if r.ok:
            res = r.json()
            st.success(f"{res['inserted']} inserted, {res['skipped']} skipped, "
                       f"{len(res['errors'])} errors")
            for msg in res["errors"][:20]:
                st.warning(msg)
        else:
            st.error(r.json().get("error", r.text))