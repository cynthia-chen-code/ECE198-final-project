import os
from datetime import date, time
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
tab_people, tab_sugg, tab_add, tab_new, tab_appt, tab_import = st.tabs(
    ["Participants", "Suggestions", "Add session", "Add participant", "Appointments", "Import CSV"])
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

        st.markdown("**Resistance sets (last 10 sessions)**")
        if detail.get("resistance"):
            st.dataframe(pd.DataFrame(detail["resistance"]), hide_index=True, width="stretch")
        else:
            st.caption("No resistance sets yet.")  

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

            st.caption("If this participant already has a session on this date (for example from the "
                       "heart-rate monitor), the sets are added to that session.")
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
                if r.json().get("result") == "sets added":
                    st.success("Added the resistance sets to the existing session for that date. "
                               "The other fields in the form were not changed.")
                else:
                    st.success("Session saved. Go to the Participants tab to see it.")
            else:
                try:
                    msg = r.json().get("error", f"Save failed: {r.status_code}")
                except ValueError:
                    msg = f"Save failed: HTTP {r.status_code} - {r.text[:300]}"
                st.error(msg)

# ------------------------------------------------------------ Add participant
with tab_new:
    ids = [int(p["participant_id"][1:]) for p in participants
           if p["participant_id"][1:].isdigit()]
    next_id = f"P{(max(ids) + 1 if ids else 1):03d}"

    if "added_msg" in st.session_state:
        st.success(st.session_state.pop("added_msg"))
    with st.form("add_participant_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        new_id = c1.text_input("Participant ID", value=next_id)
        dob = c2.date_input("Date of birth", value=date(1950, 1, 1),
                            min_value=date(1900, 1, 1), max_value=date.today())
        c1, c2 = st.columns(2)
        first_name = c1.text_input("First name")
        last_name = c2.text_input("Last name")
        c1, c2 = st.columns(2)
        phone = c1.text_input("Phone")
        email = c2.text_input("Email")
        street = st.text_input("Street")
        c1, c2, c3 = st.columns(3)
        city = c1.text_input("City", value="Waterloo")
        province = c2.text_input("Province", value="ON")
        postal_code = c3.text_input("Postal code")
        limitations = st.text_area("Limitations (anything the exercise team should know)")
        c1, c2 = st.columns(2)
        resting_hr = c1.number_input("Resting heart rate", min_value=30, max_value=120, value=70, step=1)
        max_hr = c2.number_input("Max heart rate", min_value=80, max_value=240, value=150, step=1)
        add_clicked = st.form_submit_button("Add participant")

    if add_clicked:
        row = {"participant_id": new_id.strip(), "first_name": first_name.strip(),
               "last_name": last_name.strip(), "date_of_birth": str(dob),
               "phone": phone or None, "email": email or None, "street": street or None,
               "city": city or None, "province": province or None,
               "postal_code": postal_code or None, "limitations": limitations or None,
               "resting_hr": int(resting_hr), "max_hr": int(max_hr)}
        r = rq.post(f"{API_URL}/api/participants", json=row, timeout=30)
        if r.ok:
            st.session_state["added_msg"] = f"{row['first_name']} {row['last_name']} added as {row['participant_id']}."
            st.rerun()
        else:
            try:
                msg = r.json().get("error", f"Save failed: {r.status_code}")
            except ValueError:
                msg = f"Save failed: HTTP {r.status_code} - {r.text[:300]}"
            st.error(msg)
        
# ---------------------------------------------------------------- Appointments
with tab_appt:
    by_id_ap = {p["participant_id"]: p for p in participants}
    if not by_id_ap:
        st.info("No participants yet.")
    else:
        pid_ap = st.selectbox(
            "Participant", list(by_id_ap), key="appt_pid",
            format_func=lambda i: f"{by_id_ap[i]['full_name']} ({i})")

        if "appt_msg" in st.session_state:
            st.success(st.session_state.pop("appt_msg"))

        try:
            appts = api_get(f"/api/participants/{pid_ap}/appointments")["data"]
        except rq.exceptions.RequestException as e:
            st.error(f"Could not load appointments: {e}")
            appts = []

        st.markdown("**Schedule a new appointment**")
        with st.form("schedule_appt_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            appt_date = c1.date_input("Date", value=date.today())
            appt_time = c2.time_input("Time", value=time(10, 0))
            appt_type = c3.selectbox("Type", ["training", "assessment"])
            schedule_clicked = st.form_submit_button("Schedule")
        if schedule_clicked:
            r = rq.post(f"{API_URL}/api/participants/{pid_ap}/appointments",
                        json={"appt_datetime": f"{appt_date} {appt_time.strftime('%H:%M')}",
                              "appt_type": appt_type}, timeout=30)
            if r.ok:
                st.session_state["appt_msg"] = f"Scheduled a {appt_type} on {appt_date} at {appt_time.strftime('%H:%M')}."
                st.rerun()
            else:
                try:
                    st.error(r.json().get("error", f"Save failed: {r.status_code}"))
                except ValueError:
                    st.error(f"Save failed: HTTP {r.status_code} - {r.text[:300]}")

        st.markdown("**Appointments (newest first)**")
        if appts:
            st.dataframe(pd.DataFrame(appts)[["appt_id", "when", "appt_type", "appt_status"]]
                         .rename(columns={"appt_id": "ID", "when": "When", "appt_type": "Type",
                                          "appt_status": "Status"}),
                         hide_index=True, width="stretch")

            st.markdown("**Mark an appointment**")
            with st.form("appt_status_form", clear_on_submit=True):
                c1, c2 = st.columns([3, 1])
                chosen = c1.selectbox(
                    "Appointment", [a["appt_id"] for a in appts],
                    format_func=lambda i: next(
                        f"{a['when']}  {a['appt_type']}  (now: {a['appt_status']})"
                        for a in appts if a["appt_id"] == i))
                new_status = c2.selectbox("New status", ["attended", "missed", "cancelled", "scheduled"])
                status_clicked = st.form_submit_button("Update status")
            if status_clicked:
                r = rq.post(f"{API_URL}/api/participants/{pid_ap}/appointments/{chosen}/status",
                            json={"status": new_status}, timeout=30)
                if r.ok:
                    st.session_state["appt_msg"] = f"Appointment marked {new_status}."
                    st.rerun()
                else:
                    try:
                        st.error(r.json().get("error", f"Save failed: {r.status_code}"))
                    except ValueError:
                        st.error(f"Save failed: HTTP {r.status_code} - {r.text[:300]}")
        else:
            st.caption("No appointments yet.")
                           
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
