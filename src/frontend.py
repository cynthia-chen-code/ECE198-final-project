import os
from datetime import date
import pandas as pd
import requests as rq
import streamlit as st

API_URL = "http://127.0.0.1:5001"
EQUIPMENT = ["treadmill", "recumbent bike", "elliptical"]
CATALOG_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "reference", "exercise_catalog.csv")
catalog = pd.read_csv(CATALOG_PATH)
CATEGORIES = list(dict.fromkeys(catalog["category"]))
EXERCISES = sorted(catalog["exercise"])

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
tab_people, tab_sugg, tab_add, tab_import = st.tabs( ["Participants", "Suggestions", "Add session", "Import CSV"])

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

# ------------------------------------------------------------------ Add session
with tab_add:
    if not participants:
        st.info("No participants yet.")
    else:
        by_id_add = {p["participant_id"]: p for p in participants}
        with st.form("add_session_form", clear_on_submit=False):
            pid_add = st.selectbox(
                "Participant", list(by_id_add),
                format_func=lambda i: f"{by_id_add[i]['full_name']} ({i})")
            c1, c2, c3 = st.columns(3)
            session_date = c1.date_input("Session date", max_value=date.today())
            equipment = c2.selectbox("Equipment", EQUIPMENT)
            minutes_done = c3.number_input("Minutes done", min_value=0.0, step=1.0)

            c1, c2, c3 = st.columns(3)
            prescribed_min = c1.number_input("Minutes prescribed", min_value=0.0, step=1.0)
            avg_hr = c2.number_input("Average heart rate", min_value=0, step=1)
            peak_hr = c3.number_input("Peak heart rate", min_value=0, step=1)

            c1, c2, c3 = st.columns(3)
            min_in_zone = c1.number_input("Minutes in zone", min_value=0.0, step=1.0)
            min_below = c2.number_input("Minutes below zone", min_value=0.0, step=1.0)
            min_above = c3.number_input("Minutes above zone", min_value=0.0, step=1.0)

            c1, c2 = st.columns(2)
            effort = c1.slider("Effort (1 = very easy, 10 = maximal)", 1, 10, 5)
            pain = c2.slider("Pain (0 = none, 10 = worst)", 0, 10, 0)
            pain_location = st.text_input("Pain location (if any)")
            request_text = st.text_area("Anything the participant asked for?")

            st.markdown("**Resistance sets** (leave empty if none)")
            sets_df = st.data_editor(
                pd.DataFrame({"category": pd.Series(dtype="str"),
                              "exercise": pd.Series(dtype="str"),
                              "set_num": pd.Series(dtype="Int64"),
                              "reps_completed": pd.Series(dtype="Int64"),
                              "load_kg": pd.Series(dtype="float"),
                              "form_ok": pd.Series(dtype="Int64")}),
                num_rows="dynamic", hide_index=True, width="stretch",
                column_config={
                    "category": st.column_config.SelectboxColumn("category", options=CATEGORIES),
                    "exercise": st.column_config.SelectboxColumn("exercise", options=EXERCISES),
                    "form_ok": st.column_config.SelectboxColumn(
                        "form_ok (1 = good, 0 = poor)", options=[0, 1])},
                key="sets_editor")
            submitted = st.form_submit_button("Save session")

        if submitted:
            session = {
                "session_date": str(session_date),
                "equipment": equipment or None,
                "minutes_done": minutes_done,
                "prescribed_min": prescribed_min or None,
                "avg_hr": avg_hr or None,
                "peak_hr": peak_hr or None,
                "min_in_zone": min_in_zone,
                "min_below_zone": min_below,
                "min_above_zone": min_above,
                "effort": effort,
                "pain": pain,
                "pain_location": pain_location or None,
                "participant_request": request_text or None,
            }
            sets = [{k: (None if pd.isna(v) else (int(v) if k in ("set_num", "reps_completed", "form_ok") else v))
                     for k, v in row.items()}
                    for row in sets_df.to_dict("records")
                    if row.get("exercise")]
            valid = set(zip(catalog["category"], catalog["exercise"]))
            bad = [s for s in sets if (s["category"], s["exercise"]) not in valid]
            if bad:
                st.error(f"{bad[0]['exercise']} doesn't belong to category {bad[0]['category']}. Check the table.")
                st.stop()
            r = rq.post(f"{API_URL}/api/participants/{pid_add}/sessions",
                        json={"session": session, "sets": sets}, timeout=30)
            if r.ok:
                st.success("Session saved. Go to the Participants tab to see it.")
            else:
                try:
                    msg = r.json().get("error", f"Save failed: {r.status_code}")
                except ValueError:
                    msg = f"Save failed: HTTP {r.status_code} - {r.text[:300]}"
                st.error(msg)
                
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
