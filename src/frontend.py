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
st.markdown(
    """
    <style>
    .appview-container .main .block-container{{
        padding-top: {padding_top}rem;    }}
    </style>
    """,
    unsafe_allow_html=True,
)


def api_get(path, **params):
    r = rq.get(f"{API_URL}{path}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


try:
    participants = api_get("/api/participants")["data"]
except rq.exceptions.RequestException as e:
    st.error(f"Could not reach the Flask API: {e}")
    st.stop()

try:
    staff = api_get("/api/staff", active=1)["data"]
except rq.exceptions.RequestException:
    staff = []
STAFF_LABEL = {s["staff_id"]: f"{s['name']} ({s['role'] or 'staff'})" for s in staff}

st.title("CCCare")
tab_people, tab_sugg, tab_add, tab_new, tab_appt, tab_doses, tab_staff, tab_import = st.tabs(
    ["Participants", "Suggestions", "Add session", "Add participant", "Appointments", "Doses", "Staff",
     "Import CSV"])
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
            sess = pd.DataFrame(detail["sessions"])
            sess = sess.sort_values("date", ascending=False)
            last = sess.iloc[0]

            def _num(v):
                return None if v is None or pd.isna(v) else float(v)

            avg, peak = _num(last.get("avg_hr")), _num(last.get("peak_hr"))
            above, in_zone = _num(last.get("above_zone")), _num(last.get("in_zone"))
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Latest session", str(last.get("date", "-")))
            m2.metric("Avg HR", "-" if avg is None else round(avg))
            m3.metric("Peak HR", "-" if peak is None else round(peak))
            m4.metric("Minutes in zone", "-" if in_zone is None else in_zone)

            over_max = peak is not None and p["max_hr"] and peak > p["max_hr"]
            if (above or 0) > 0 or over_max:
                msgs = []
                if (above or 0) > 0:
                    msgs.append(f"{above:g} min above the target zone")
                if over_max:
                    msgs.append(f"peak HR {peak:g} is over this participant's max of {p['max_hr']}")
                st.warning("Latest session: " + "; ".join(msgs) + ".")
            elif in_zone is not None and in_zone > 0:
                st.success("Latest session reached the target zone.")

            st.dataframe(
                sess.rename(columns={
                    "date": "Date", "equipment": "Equipment", "done_min": "Minutes done",
                    "prescribed_min": "Prescribed min", "avg_hr": "Avg HR", "peak_hr": "Peak HR",
                    "in_zone": "In zone (min)", "below_zone": "Below zone (min)",
                    "above_zone": "Above zone (min)", "effort": "Effort", "pain": "Pain",
                    "pain_location": "Pain location", "request": "Request"}),
                hide_index=True, width="stretch")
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

    if "sugg_msg" in st.session_state:
        st.success(st.session_state.pop("sugg_msg"))
    decider = st.selectbox(
        "Deciding as", list(STAFF_LABEL) or [None], key="decider",
        format_func=lambda i: STAFF_LABEL.get(i, "(add a staff member first)"))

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
                        json={"decision": decision, "staff_id": decider}, timeout=10)
                    if d.ok:
                        st.session_state["sugg_msg"] = (
                            f"{s['participant_id']} · {s['rule_name']}: {d.json().get('result', decision)}")
                        st.rerun()
                    else:
                        try:
                            st.error(d.json().get("error", f"Failed: {d.status_code}"))
                        except ValueError:
                            st.error(f"Failed: HTTP {d.status_code}")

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


# ---------------------------------------------------------------------- Doses
with tab_doses:
    by_id_d = {p["participant_id"]: p for p in participants}
    if not by_id_d:
        st.info("No participants yet.")
    else:
        pid_d = st.selectbox(
            "Participant", list(by_id_d), key="dose_pid",
            format_func=lambda i: f"{by_id_d[i]['full_name']} ({i})")

        if "dose_msg" in st.session_state:
            st.success(st.session_state.pop("dose_msg"))

        try:
            doses = api_get(f"/api/participants/{pid_d}/doses")["data"]
        except rq.exceptions.RequestException as e:
            st.error(f"Could not load doses: {e}")
            doses = []

        st.markdown("**Current prescription**")
        if doses:
            st.dataframe(
                pd.DataFrame(doses)[["doses_type", "category", "exercise", "load_kg", "dose_sets", "reps",
                                     "duration_min", "intensity_low_bpm", "intensity_high_bpm",
                                     "dose_version", "created_date", "approved_by"]],
                hide_index=True, width="stretch")
        else:
            st.caption("No active doses.")

        if not staff:
            st.warning("Add a staff member first (Staff tab): every prescription change records who approved it.")
        else:
            def post_dose(payload):
                r = rq.post(f"{API_URL}/api/participants/{pid_d}/doses", json=payload, timeout=30)
                if r.ok:
                    st.session_state["dose_msg"] = f"Saved: {r.json().get('result', 'ok')}."
                    st.rerun()
                try:
                    st.error(r.json().get("error", f"Save failed: {r.status_code}"))
                except ValueError:
                    st.error(f"Save failed: HTTP {r.status_code} - {r.text[:300]}")

            if doses:
                st.markdown("**Change a dose** (the old version is kept in the history)")
                picked = st.selectbox(
                    "Dose", [d["dose_id"] for d in doses], key="dose_pick",
                    format_func=lambda i: next(
                        f"{d['doses_type']}: {d['exercise']} (version {d['dose_version']})"
                        for d in doses if d["dose_id"] == i))
                cur = next(d for d in doses if d["dose_id"] == picked)
                with st.form("edit_dose_form"):
                    new = {}
                    c1, c2, c3 = st.columns(3)
                    if cur["doses_type"] == "aerobic":
                        new["duration_min"] = c1.number_input(
                            "Minutes", min_value=0.0, step=1.0, value=float(cur["duration_min"] or 0), key=f"dur_{picked}")
                        new["intensity_low_bpm"] = c2.number_input(
                            "Low heart rate", min_value=0, step=1, value=int(cur["intensity_low_bpm"] or 0), key=f"lo_{picked}")
                        new["intensity_high_bpm"] = c3.number_input(
                            "High heart rate", min_value=0, step=1, value=int(cur["intensity_high_bpm"] or 0), key=f"hi_{picked}")
                    else:
                        new["dose_sets"] = c1.number_input(
                            "Sets", min_value=0, max_value=5, step=1, value=int(cur["dose_sets"] or 0), key=f"sets_{picked}")
                        new["reps"] = c2.number_input(
                            "Reps", min_value=0, max_value=30, step=1, value=int(cur["reps"] or 0), key=f"reps_{picked}")
                        if cur["doses_type"] == "resistance":
                            new["load_kg"] = c3.number_input(
                                "Load (kg, 0 = bodyweight)", min_value=0.0, step=0.5,
                                value=float(cur["load_kg"] or 0), key=f"load_{picked}")
                    approver = st.selectbox("Approved by", list(STAFF_LABEL),
                                            format_func=STAFF_LABEL.get, key=f"appr_{picked}")
                    save_clicked = st.form_submit_button("Save new version")
                if save_clicked:
                    payload = {k: (v or None) for k, v in new.items()}     # 0 means "none"
                    payload.update({"doses_type": cur["doses_type"], "category": cur["category"],
                                    "exercise": cur["exercise"], "approved_by_staff_id": approver})
                    post_dose(payload)

            st.markdown("**Add a new exercise to the program**")
            cat_new = st.selectbox("Category", CATEGORIES, key="new_dose_cat")
            ex_new = st.selectbox(
                "Exercise", sorted(catalog.loc[catalog["category"] == cat_new, "exercise"]), key="new_dose_ex")
            c1, c2, c3 = st.columns(3)
            sets_new = c1.number_input("Sets", min_value=1, max_value=2, value=2, key="new_dose_sets")
            reps_new = c2.number_input("Reps", min_value=1, max_value=20, value=10, key="new_dose_reps")
            load_new = c3.number_input("Load (kg, 0 = bodyweight)", min_value=0.0, step=0.5, key="new_dose_load")
            approver_new = st.selectbox("Approved by", list(STAFF_LABEL), format_func=STAFF_LABEL.get,
                                        key="new_dose_appr")
            if st.button("Add exercise", key="new_dose_btn"):
                kind = {"Mobility": "mobility", "Stretches": "stretches"}.get(cat_new, "resistance")
                post_dose({"doses_type": kind, "category": cat_new, "exercise": ex_new,
                           "dose_sets": int(sets_new), "reps": int(reps_new),
                           "load_kg": (float(load_new) or None) if kind == "resistance" else None,
                           "approved_by_staff_id": approver_new})

# ----------------------------------------------------------------------- Staff
with tab_staff:
    if "staff_msg" in st.session_state:
        st.success(st.session_state.pop("staff_msg"))

    st.markdown("**Add a staff member**")
    with st.form("add_staff_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        st_first = c1.text_input("First name")
        st_last = c2.text_input("Last name")
        c1, c2, c3 = st.columns(3)
        st_role = c1.selectbox("Role", ["kinesiologist", "clinical exercise physiologist",
                                        "physiotherapist", "other"])
        st_email = c2.text_input("Email")
        st_phone = c3.text_input("Phone")
        add_staff_clicked = st.form_submit_button("Add staff member")
    if add_staff_clicked:
        r = rq.post(f"{API_URL}/api/staff",
                    json={"first_name": st_first, "last_name": st_last, "role": st_role,
                          "email": st_email, "phone": st_phone}, timeout=30)
        if r.ok:
            st.session_state["staff_msg"] = f"Added {st_first} {st_last}."
            st.rerun()
        else:
            try:
                st.error(r.json().get("error", f"Save failed: {r.status_code}"))
            except ValueError:
                st.error(f"Save failed: HTTP {r.status_code} - {r.text[:300]}")

    st.markdown("**All staff**")
    try:
        all_staff = api_get("/api/staff")["data"]
    except rq.exceptions.RequestException as e:
        st.error(f"Could not load staff: {e}")
        all_staff = []
    if all_staff:
        st.dataframe(pd.DataFrame(all_staff).rename(columns={
            "staff_id": "ID", "name": "Name", "role": "Role", "email": "Email",
            "phone": "Phone", "is_active": "Active"}), hide_index=True, width="stretch")
        c1, c2 = st.columns([3, 1])
        who = c1.selectbox("Staff member", [s["staff_id"] for s in all_staff], key="staff_toggle_pick",
                           format_func=lambda i: next(
                               f"{s['name']} ({'active' if s['is_active'] else 'inactive'})"
                               for s in all_staff if s["staff_id"] == i))
        is_now_active = next(s["is_active"] for s in all_staff if s["staff_id"] == who)
        if c2.button("Deactivate" if is_now_active else "Reactivate", key="staff_toggle_btn"):
            r = rq.post(f"{API_URL}/api/staff/{who}/active", json={"active": not is_now_active}, timeout=30)
            if r.ok:
                st.session_state["staff_msg"] = "Updated."
                st.rerun()
            else:
                st.error(r.json().get("error", f"Failed: {r.status_code}"))
        st.caption("Inactive staff can't be picked for new approvals, but their old records stay.")
    else:
        st.caption("No staff yet.")
        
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
