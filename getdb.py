import os
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()  # no app here; app.py attaches it

DATABASE_URI = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://my_admin:mypassword@localhost:5432/mydb",
)
