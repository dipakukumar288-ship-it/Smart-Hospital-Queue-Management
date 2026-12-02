"""
Smart Hospital Queue Management System (HS07)
Phase 1: Database setup, authentication, and role-based dashboards.
"""

from functools import wraps
import os

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from models.database import User, db

# Create the Flask application instance
app = Flask(__name__)

# Secret key is required for Flask sessions, flash messages, and Flask-Login
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "smart-hospital-dev-secret-key")

# Store the SQLite database at instance/hospital.db
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///hospital.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Connect SQLAlchemy to this Flask app
db.init_app(app)

# Configure Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"

# Map each user role to its dashboard route name
ROLE_DASHBOARDS = {
    "patient": "patient_dashboard",
    "doctor": "doctor_dashboard",
    "receptionist": "receptionist_dashboard",
    "admin": "admin_dashboard",
}


@login_manager.user_loader
def load_user(user_id):
    """Tell Flask-Login how to load a user from the session user ID."""
    return db.session.get(User, int(user_id))


def redirect_to_dashboard(role):
    """Redirect a user to the dashboard that matches their role."""
    endpoint = ROLE_DASHBOARDS.get(role, "index")
    return redirect(url_for(endpoint))


def role_required(role):
    """Decorator that ensures the user is logged in AND has the required role."""
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped_view(*args, **kwargs):
            if current_user.role != role:
                flash("Access denied. You do not have permission to view that page.", "danger")
                return redirect_to_dashboard(current_user.role)
            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator


# Ensure the instance folder exists and create database tables on startup
os.makedirs(app.instance_path, exist_ok=True)
with app.app_context():
    db.create_all()


# Home page route
@app.route("/")
def index():
    return render_template("index.html")


# Registration route (new users always register as patients)
@app.route("/register", methods=["GET", "POST"])
def register():
    # Logged-in users should go straight to their own dashboard
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user.role)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Validate that no required field is empty
        if not name or not email or not phone or not password or not confirm_password:
            flash("Please fill in all fields.", "danger")
            return render_template("register.html")

        # Validate that password and confirm password match
        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")

        # Reject duplicate email addresses
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("An account with this email already exists.", "danger")
            return render_template("register.html")

        # Create the new patient account with a hashed password
        new_user = User(name=name, email=email, phone=phone, role="patient")
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        flash("Registration successful! You can now log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


# Login route
@app.route("/login", methods=["GET", "POST"])
def login():
    # Logged-in users should go straight to their own dashboard
    if current_user.is_authenticated:
        return redirect_to_dashboard(current_user.role)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template("login.html")

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html")

        # Log the user in and send them to their role dashboard
        login_user(user)
        flash(f"Welcome back, {user.name}!", "success")
        return redirect_to_dashboard(user.role)

    return render_template("login.html")


# Logout route
@app.route("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
        flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# Role-protected dashboard routes
@app.route("/patient")
@role_required("patient")
def patient_dashboard():
    return render_template("patient/dashboard.html")


@app.route("/doctor")
@role_required("doctor")
def doctor_dashboard():
    return render_template("doctor/dashboard.html")


@app.route("/reception")
@role_required("receptionist")
def receptionist_dashboard():
    return render_template("receptionist/dashboard.html")


@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    return render_template("admin/dashboard.html")


# Start the Flask development server when running this file directly
if __name__ == "__main__":
    app.run(debug=True)
