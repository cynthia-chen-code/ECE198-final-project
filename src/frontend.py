import pandas as pd
import requests as rq
import streamlit as st

API_URL = "http://127.0.0.1:5001"

st.set_page_config(page_title="CCCare", layout="wide")


def api_get(path, **params):
    r = rq.get(f"{API_URL}{path}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


try:
    participants = api_get("/api/participants")["data"]
except rq.exceptions.RequestException as e:
    st.error(f"Could not reach the Flask API: {e}")
    st.stop()

st.title("CCCare")
tab_people, tab_sugg, tab_import = st.tabs(["Participants", "Suggestions", "Import CSV"])

# ---------------------------------------------------------------- Participants
with tab_people:
    if not participants:
        st.info("No participants yet. Use the Import CSV tab to add some.")
    else:
        st.dataframe(
            pd.DataFrame(participants).rename(columns={
                "participant_id": "ID", "full_name": "Name", "date_of_birth": "DOB",
                "phone": "Phone", "email": "Email", "city": "City",
                "resting_hr": "Resting HR", "max_hr": "Max HR",
                "limitations": "Limitations"}),
            hide_index=True, width="stretch",
        )

        by_id = {p["participant_id"]: p for p in participants}
        pid = st.selectbox(
            "Select a participant",
            list(by_id),
            format_func=lambda i: f"{by_id[i]['full_name']} ({i})",
        )

        try:
            detail = api_get(f"/api/participants/{pid}")
        except rq.exceptions.RequestException as e:
            st.error(f"Could not load {pid}: {e}")
            st.stop()

        p = detail["participant"]
        st.subheader(f"{p['full_name']} ({p['participant_id']})")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Resting HR", p["resting_hr"] or "-")
        c2.metric("Max HR", p["max_hr"] or "-")
        c3.metric("Upcoming appointments", len(detail["appointments"]))
        c4.metric("Pending suggestions", detail["pending_suggestions"])

        if p["limitations"]:
            st.warning(f"Limitations: {p['limitations']}")

        st.markdown("**Active doses**")
        if detail["doses"]:
            st.dataframe(pd.DataFrame(detail["doses"]), hide_index=True, width="stretch")
        else:
            st.caption("No active doses.")

        st.markdown("**Recent sessions**")
        if detail["sessions"]:
            st.dataframe(pd.DataFrame(detail["sessions"]), hide_index=True, width="stretch")
        else:
            st.caption("No sessions yet.")

        st.markdown("**Upcoming appointments**")
        if detail["appointments"]:
            st.dataframe(pd.DataFrame(detail["appointments"]), hide_index=True, width="stretch")
        else:
            st.caption("None scheduled.")

# ----------------------------------------------------------------- Suggestions
with tab_sugg:
    if st.button("Run rules now"):
        r = rq.post(f"{API_URL}/api/rules/run", timeout=120)
        if r.ok:
            st.success(f"Rules run as of {r.json()['as_of']}")
        else:
            st.error(r.json().get("error", f"Rule run failed: {r.status_code}"))

    try:
        pending = api_get("/api/suggestions", status="pending")["data"]
    except rq.exceptions.RequestException as e:
        st.error(f"Could not load suggestions: {e}")
        pending = []

    if not pending:
        st.info("No pending suggestions.")

    for s in pending:
        with st.container(border=True):
            st.markdown(f"**{s['participant_id']} · {s['rule_name']}**")
            st.write(s["reason"])
            st.caption(s["suggestion"])
            c1, c2 = st.columns(2)
            for col, label, decision in ((c1, "Approve", "approved"),
                                         (c2, "Reject", "rejected")):
                key = f"{decision}-{s['participant_id']}-{s['suggestion_id']}"
                if col.button(label, key=key):
                    d = rq.post(
                        f"{API_URL}/api/suggestions/{s['participant_id']}"
                        f"/{s['suggestion_id']}/decision",
                        json={"decision": decision}, timeout=10)
                    if d.ok:
                        st.rerun()
                    else:
                        st.error(f"Failed: {d.status_code}")

# ---------------------------------------------------------------------- Import
with tab_import:
    st.caption("Import in this order: participants, doses, appointments, sessions, resistance.")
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
