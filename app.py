"""
Smart Hospital Queue Management System (HS07)
Phase 0: Minimal Flask application skeleton.
"""

from flask import Flask, render_template

# Create the Flask application instance
app = Flask(__name__)


# Home page route
@app.route("/")
def index():
    return render_template("index.html")


# Authentication placeholder routes
@app.route("/login")
def login():
    return render_template("login.html")


@app.route("/register")
def register():
    return render_template("register.html")


# Role dashboard placeholder routes
@app.route("/patient")
def patient_dashboard():
    return render_template("patient/dashboard.html")


@app.route("/doctor")
def doctor_dashboard():
    return render_template("doctor/dashboard.html")


@app.route("/reception")
def receptionist_dashboard():
    return render_template("receptionist/dashboard.html")


@app.route("/admin")
def admin_dashboard():
    return render_template("admin/dashboard.html")


# Start the Flask development server when running this file directly
if __name__ == "__main__":
    app.run(debug=True)
