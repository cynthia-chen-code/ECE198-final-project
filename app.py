from flask import Flask 
app = Flask(__name__)

@app.route('/api/data')
def get_data():
    return {'data': 'Hello from Flask!'}

@app.get("/")
def health():
    return {"status": "ok"}

if __name__ == '__main__':
    app.run(debug=True, port=5000)

#export DATABASE_URL="postgresql://YOUR_MAC_USERNAME@localhost:5432/mydb"
#flask --app app.py run --debug --port 5001
#pythonanywhere.com 
