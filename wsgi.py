"""WSGI entrypoint used by Gunicorn (VPS/Docker) and as a base for passenger_wsgi.py (cPanel)."""
from app import app

if __name__ == "__main__":
    app.run()
