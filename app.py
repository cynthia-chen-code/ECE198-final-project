from flask import Flask, request, jsonify

app = Flask(__name__)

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
