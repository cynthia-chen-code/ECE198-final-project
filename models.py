import os
import re
from contextlib import contextmanager
from datetime import date, datetime

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import FetchedValue, text
from sqlalchemy.dialects.postgresql import JSONB
from werkzeug.security import generate_password_hash

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "postgresql://my_admin:mypassword@localhost:5432/mydb"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

SCHEMA_PATTERN = re.compile(r"^patient_\d+$")


class Admin(db.Model):
    __tablename__ = "admin"
    __table_args__ = (
        db.CheckConstraint("id = 1", name="ck_admin_single_row"),
        {"schema": "public"},
    )

    id = db.Column(db.Integer, primary_key=True, default=1)
    username = db.Column(db.Text, nullable=False, unique=True)
    email = db.Column(db.Text, nullable=False)
    password_hash = db.Column(db.Text, nullable=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, server_default=db.func.now()
    )


class Participant(db.Model):
    __tablename__ = "participants"
    __table_args__ = (
        db.CheckConstraint("date_of_birth <= CURRENT_DATE", name="ck_participants_dob"),
        db.CheckConstraint("resting_hr BETWEEN 30 AND 120", name="ck_participants_resting_hr"),
        db.CheckConstraint("max_hr BETWEEN 80 AND 240", name="ck_participants_max_hr"),
        {"schema": "public"},
    )

    participant_id = db.Column(db.Text, primary_key=True)
    first_name = db.Column(db.Text, nullable=False)
    last_name = db.Column(db.Text, nullable=False)
    date_of_birth = db.Column(db.Date)
    phone = db.Column(db.Text)
    email = db.Column(db.Text)
    street = db.Column(db.Text)
    city = db.Column(db.Text)
    province = db.Column(db.Text)
    postal_code = db.Column(db.Text)
    limitations = db.Column(db.Text)
    resting_hr = db.Column(db.Integer)
    max_hr = db.Column(db.Integer)
    schema_name = db.Column(db.Text, unique=True)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def __repr__(self):
        return f"<Participant {self.participant_id} {self.full_name}>"


class Staff(db.Model):
    __tablename__ = "staff"
    __table_args__ = ({"schema": "public"},)

    staff_id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.Text, nullable=False)
    last_name = db.Column(db.Text, nullable=False)
    role = db.Column(db.Text)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


# The models below live in each patient's own schema (patient_1, patient_2, ...).
# They have no schema set; the search_path decides which patient's tables are used.
# participant_id is filled in by the database (default + CHECK), so never set it here.


class Appointment(db.Model):
    __tablename__ = "appointments"

    appt_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    appt_datetime = db.Column(db.DateTime, nullable=False)
    appt_type = db.Column(db.Text, nullable=False)
    appt_status = db.Column(db.Text, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            "appt_status IN ('attended', 'missed', 'cancelled', 'scheduled')",
            name="ck_appointments_status",
        ),
    )

    staff_notes = db.relationship("StaffNote", back_populates="appointment")


class Dose(db.Model):
    __tablename__ = "doses"

    dose_id = db.Column(db.Text, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    doses_type = db.Column(db.Text, nullable=False)
    category = db.Column(db.Text)
    exercise = db.Column(db.Text)
    dose_version = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    dose_status = db.Column(db.Text, nullable=False)
    created_date = db.Column(
        db.Date, nullable=False, default=date.today, server_default=db.func.current_date()
    )
    approved_by_staff_id = db.Column(db.Integer, db.ForeignKey("public.staff.staff_id"))
    duration_min = db.Column(db.Numeric)
    intensity_low_bpm = db.Column(db.Integer)
    intensity_high_bpm = db.Column(db.Integer)
    load_kg = db.Column(db.Numeric)
    dose_sets = db.Column(db.Integer)
    reps = db.Column(db.Integer)

    __table_args__ = (
        db.CheckConstraint(
            "doses_type IN ('aerobic', 'resistance', 'mobility', 'stretches')",
            name="ck_doses_type",
        ),
        db.CheckConstraint("dose_status IN ('active', 'superseded')", name="ck_doses_status"),
        db.CheckConstraint("duration_min > 0", name="ck_doses_duration"),
        db.CheckConstraint("intensity_low_bpm > 0", name="ck_doses_int_low"),
        db.CheckConstraint("intensity_high_bpm > 0", name="ck_doses_int_high"),
    )

    suggestions = db.relationship("Suggestion", back_populates="target_dose")


class Session(db.Model):
    __tablename__ = "sessions"

    session_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    session_date = db.Column(db.Date, nullable=False)
    equipment = db.Column(db.Text)
    minutes_done = db.Column(db.Numeric)
    prescribed_min = db.Column(db.Numeric)
    avg_hr = db.Column(db.Numeric)
    peak_hr = db.Column(db.Integer)
    min_in_zone = db.Column(db.Numeric)
    min_below_zone = db.Column(db.Numeric)
    min_above_zone = db.Column(db.Numeric)
    effort = db.Column(db.Integer)
    pain = db.Column(db.Integer)
    pain_location = db.Column(db.Text)
    participant_request = db.Column(db.Text)

    __table_args__ = (
        db.UniqueConstraint("participant_id", "session_date", name="uq_sessions_participant_date"),
        db.CheckConstraint("minutes_done >= 0", name="ck_sessions_minutes_done"),
        db.CheckConstraint("prescribed_min >= 0", name="ck_sessions_prescribed_min"),
        db.CheckConstraint("effort BETWEEN 1 AND 10", name="ck_sessions_effort"),
        db.CheckConstraint("pain BETWEEN 0 AND 10", name="ck_sessions_pain"),
    )

    resistance_sets = db.relationship(
        "Resistance", back_populates="session", cascade="all, delete-orphan"
    )


class Resistance(db.Model):
    __tablename__ = "resistance"

    resistance_id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.session_id"), nullable=False)
    category = db.Column(db.Text)
    exercise = db.Column(db.Text)
    set_num = db.Column(db.Integer)
    reps_completed = db.Column(db.Integer)
    load_kg = db.Column(db.Numeric)
    form_ok = db.Column(db.Integer)

    __table_args__ = (
        db.CheckConstraint("set_num >= 1", name="ck_resistance_set_num"),
        db.CheckConstraint("reps_completed >= 0", name="ck_resistance_reps"),
        db.CheckConstraint("load_kg >= 0", name="ck_resistance_load"),
        db.CheckConstraint("form_ok IN (0, 1)", name="ck_resistance_form_ok"),
    )

    session = db.relationship("Session", back_populates="resistance_sets")


class Suggestion(db.Model):
    __tablename__ = "suggestions"

    suggestion_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    rule_name = db.Column(db.Text)
    reason = db.Column(db.Text)
    suggestion = db.Column(db.Text)
    status = db.Column(db.Text, nullable=False, default="pending", server_default="pending")
    created_at = db.Column(
        db.DateTime, nullable=False, default=datetime.utcnow, server_default=db.func.now()
    )
    decided_by_staff_id = db.Column(db.Integer, db.ForeignKey("public.staff.staff_id"))
    decided_at = db.Column(db.DateTime)
    target_dose_id = db.Column(db.Text, db.ForeignKey("doses.dose_id"))
    proposed_change = db.Column(JSONB)

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name="ck_suggestions_status"
        ),
    )

    target_dose = db.relationship("Dose", back_populates="suggestions")


class StaffNote(db.Model):
    __tablename__ = "staff_notes"

    note_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    appt_id = db.Column(db.Integer, db.ForeignKey("appointments.appt_id"))
    author_staff_id = db.Column(
        db.Integer, db.ForeignKey("public.staff.staff_id"), nullable=False
    )
    author_role = db.Column(db.Text)
    note_date = db.Column(
        db.Date, nullable=False, default=date.today, server_default=db.func.current_date()
    )
    note_text = db.Column(db.Text, nullable=False)

    appointment = db.relationship("Appointment", back_populates="staff_notes")


class EmergencyContact(db.Model):
    __tablename__ = "emergency_contacts"

    contact_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    name = db.Column(db.Text, nullable=False)
    relationship_to_patient = db.Column("relationship", db.Text)
    phone = db.Column(db.Text, nullable=False)


class Condition(db.Model):
    __tablename__ = "conditions"

    condition_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    condition_name = db.Column(db.Text, nullable=False)
    date_diagnosed = db.Column(db.Date)
    status = db.Column(db.Text, nullable=False, default="active", server_default="active")
    notes = db.Column(db.Text)


class Medication(db.Model):
    __tablename__ = "medications"

    medication_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    medication_name = db.Column(db.Text, nullable=False)
    dose = db.Column(db.Text)
    start_date = db.Column(db.Date)
    affects_heart_rate = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )


class Referral(db.Model):
    __tablename__ = "referrals"

    referral_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    referring_doctor = db.Column(db.Text)
    referral_date = db.Column(db.Date)
    reason = db.Column(db.Text)


class Assessment(db.Model):
    __tablename__ = "assessments"

    assessment_id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(
        db.Text,
        db.ForeignKey("public.participants.participant_id"),
        nullable=False,
        server_default=FetchedValue(),
    )
    appt_id = db.Column(db.Integer, db.ForeignKey("appointments.appt_id"))
    assessment_date = db.Column(db.Date, nullable=False)
    systolic_bp = db.Column(db.Integer)
    diastolic_bp = db.Column(db.Integer)
    height_cm = db.Column(db.Numeric)
    weight_kg = db.Column(db.Numeric)
    walk_test_m = db.Column(db.Numeric)


@contextmanager
def patient_schema(participant_id):
    """Point all queries at one patient's tables for the duration of the block."""
    patient = db.session.get(Participant, participant_id)
    if patient is None:
        raise ValueError(f"No patient with id {participant_id!r}")
    if not patient.schema_name or not SCHEMA_PATTERN.match(patient.schema_name):
        raise ValueError(f"Invalid schema for patient {participant_id!r}")

    db.session.execute(text(f'SET search_path TO "{patient.schema_name}", public'))
    try:
        yield patient
    except Exception:
        db.session.rollback()
        raise
    finally:
        db.session.execute(text("RESET search_path"))
        db.session.commit()


def set_admin(username, email, password):
    admin = db.session.get(Admin, 1)
    if admin is None:
        admin = Admin(id=1, username=username, email=email,
                      password_hash=generate_password_hash(password))
        db.session.add(admin)
    else:
        admin.username = username
        admin.email = email
        admin.password_hash = generate_password_hash(password)
    db.session.commit()
    return admin


def create_patient(participant_id, first_name, last_name, date_of_birth=None,
                   phone=None, email=None, street=None, city=None, province=None,
                   postal_code=None, limitations=None, resting_hr=None, max_hr=None):
    """Creates the participant row AND that patient's own schema and tables.
    Diagnosis is no longer stored here: add rows to the patient's conditions table."""
    schema = db.session.execute(
        text("SELECT public.create_patient(:pid, :fn, :ln, :dob, :phone, :email, "
             ":street, :city, :prov, :postal, :lim, :rhr, :mhr)"),
        {"pid": participant_id, "fn": first_name, "ln": last_name, "dob": date_of_birth,
         "phone": phone, "email": email, "street": street, "city": city,
         "prov": province, "postal": postal_code, "lim": limitations,
         "rhr": resting_hr, "mhr": max_hr},
    ).scalar()
    db.session.commit()
    return schema


def drop_patient(participant_id):
    db.session.execute(text("SELECT public.drop_patient(:pid)"), {"pid": participant_id})
    db.session.commit()


def list_patients():
    return Participant.query.order_by(Participant.last_name, Participant.first_name).all()


def active_doses():
    return (
        Dose.query.filter_by(dose_status="active")
        .order_by(Dose.doses_type, Dose.exercise)
        .all()
    )


def recent_sessions(limit=10):
    return Session.query.order_by(Session.session_date.desc()).limit(limit).all()


def upcoming_appointments():
    return (
        Appointment.query.filter(
            Appointment.appt_status == "scheduled",
            Appointment.appt_datetime >= datetime.now(),
        )
        .order_by(Appointment.appt_datetime)
        .all()
    )


def pending_suggestions():
    return Suggestion.query.filter_by(status="pending").order_by(Suggestion.created_at).all()


def approve_suggestion(suggestion_id, staff_id):
    s = db.session.get(Suggestion, suggestion_id)
    if s is None:
        raise ValueError(f"Suggestion {suggestion_id} not found")
    s.status = "approved"
    s.decided_by_staff_id = staff_id
    s.decided_at = datetime.utcnow()
    db.session.commit()
    return s


def add_staff_note(author_staff_id, note_text, author_role=None, appt_id=None):
    note = StaffNote(author_staff_id=author_staff_id, author_role=author_role,
                     note_text=note_text, appt_id=appt_id)
    db.session.add(note)
    db.session.commit()
    return note


def zone_adherence():
    row = db.session.query(
        db.func.coalesce(db.func.sum(Session.min_in_zone), 0),
        db.func.coalesce(db.func.sum(Session.min_below_zone), 0),
        db.func.coalesce(db.func.sum(Session.min_above_zone), 0),
    ).one()
    return {"in_zone": row[0], "below_zone": row[1], "above_zone": row[2]}


if __name__ == "__main__":
    with app.app_context():
        for p in list_patients():
            with patient_schema(p.participant_id):
                print(p, "| active doses:", len(active_doses()))
                for s in recent_sessions(limit=3):
                    print(f"   {s.session_date}  done={s.minutes_done}/{s.prescribed_min} min  pain={s.pain}")
                print("   pending suggestions:", len(pending_suggestions()))