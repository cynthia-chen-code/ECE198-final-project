from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
#app.config["SQLALCHEMY_DATABASE_URI"] = "postgresql+psycopg://postgres:yourpassword@localhost:5432/mydb"

# class User(db.Model):
#     __tablename__ = "users"
#     id = db.Column(db.Integer, primary_key=True)
#     username = db.Column(db.String(80), nullable=False)

# @app.route("/users")
# def get_users():
#     # Read all users from PostgreSQL
#     users = db.session.execute(db.select(User)).scalars().all()
#     return {"users": [u.username for u in users]}

@app.route('/api/data', methods=['GET'])
def get_data():
    return jsonify({'data': 'Hello from Flask!'})

@app.route('/')
def home():
    return "Welcome to Flask!"

@app.get("/")
def health():
    return {"status": "ok"}

if __name__ == '__main__':
    app.run(debug=True, port=5000)

#export DATABASE_URL="postgresql://YOUR_MAC_USERNAME@localhost:5432/mydb"
#source .venv/bin/activate
#flask --app app.py run --debug --port 5001

#pythonanywhere.com 
