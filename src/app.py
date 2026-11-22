import io
from flask import Flask, request, jsonify
from getdb import db, DATABASE_URI
from csv_import import import_csv, IMPORT_ORDER

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URI
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db.init_app(app)

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False)

with app.app_context():
    db.create_all()

@app.route('/')
def home():
    return "Welcome to Flask!"

@app.get("/")
def health():
    return {"status": "ok"}

@app.get("/api/data")
def get_data():
    users = db.session.execute(db.select(User).order_by(User.id)).scalars().all()
    return jsonify({"data": [{"id": u.id, "username": u.username} for u in users]})

@app.get("/api/me")
def me():
    # PLACEHOLDER: replace with real auth (token/session) later
    user_id = request.args.get("user_id", type=int)
    user = db.session.get(User, user_id) if user_id else None
    if not user:
        return {"error": "not found"}, 404
    return {"id": user.id, "name": user.username}

@app.post("/api/data/bulk")
def save_bulk():
    rows = request.get_json()
    keep_ids = set()

    for row in rows:
        username = (row.get("username") or "").strip()
        if not username:
            continue
        user = db.session.get(User, int(row["id"])) if row.get("id") is not None else None
        if user:
            user.username = username
        else:
            user = User(username=username)
            db.session.add(user)
            db.session.flush()  # assigns user.id
        keep_ids.add(user.id)
    # rows removed in the editor get deleted
    db.session.execute(db.delete(User).where(User.id.not_in(keep_ids)))
    db.session.commit()
    return {"saved": len(keep_ids)}

@app.post("/api/import/<kind>")
def api_import(kind):
    if kind not in IMPORT_ORDER:
        return jsonify(error=f"kind must be one of {IMPORT_ORDER}"), 400
    f = request.files.get("file")
    if f is None or not f.filename.lower().endswith(".csv"):
        return jsonify(error="Please upload a .csv file"), 400
    try:
        text_data = f.read().decode("utf-8-sig")
        stream = io.StringIO(text_data, newline="")
        return jsonify(import_csv(kind, stream))
    except UnicodeDecodeError:
        return jsonify(error="File must be UTF-8 encoded"), 400
    except Exception as e:
        db.session.rollback()
        return jsonify(error=f"Import failed: {e}"), 500

if __name__ == "__main__":
    app.run(debug=True, port=5001)