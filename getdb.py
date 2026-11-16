
class Session(db.Model):
    __tablename__ = "sessions"
    session_id = db.Column(db.Integer, primary_key = True)
    date = db.Column(db.Date)
    is_active = db.Column(db.Boolean, default = False) 
    is_scheduled = db.Column(db.Boolean, default = True) 
    patient_id = db.Column(db.Integer, db.ForeignKey("patient_list.patient_id"))
    cardio_id = db.Column(db.Integer, db.ForeignKey("cardio.cardio_id"))
    mobility_id = db.Column(db.Integer, db.ForeignKey("mobility.mobility_id"))
    squat_lunge_id = db.Column(db.Integer, db.ForeignKey("squat_lunge.squat_lunge_id"))
    push_id = db.Column(db.Integer, db.ForeignKey("push.push_id"))
    pull_id = db.Column(db.Integer, db.ForeignKey("pull.pull_id"))
    hinge_id = db.Column(db.Integer, db.ForeignKey("hinge.hinge_id"))
    carry_id = db.Column(db.Integer, db.ForeignKey("carry.carry_id"))
    core_id = db.Column(db.Integer, db.ForeignKey("core.core_id"))
    stretch_id = db.Column(db.Integer, db.ForeignKey("stretch.stretch_id"))
    heart_rate_id = db.Column(db.Integer, db.ForeignKey("heart_rate.heart_rate_id"))

    patient = db.relationship("Patient", back_populates = "sessions")

class Push(db.Model):
    __tablename__ = "push"
    push_id = db.Column(db.Integer, primary_key = True)
    exercise_name = db.Column(db.String)
    reps = db.Column(db.Integer, default = 0)
    target_reps = db.Column(db.Integer)
    weight_lbs = db.Column(db.Float)
    sessions = db.relationship("Session", backref = backref("push"))

class PushForm(FlaskForm):
    exercise_name = StringField('Push Exercise Name')
    target_reps = IntegerField('Target Reps', validators=[Optional()])
    weight_lbs = FloatField('Weight (lbs)', validators=[Optional()])