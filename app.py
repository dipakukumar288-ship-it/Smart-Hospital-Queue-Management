"""
Smart Hospital Queue Management System (HS07)
Phase 2: Patient booking flow with automatic token generation.
"""

from datetime import date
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

from models.database import Appointment, Doctor, User, db
from utils import STATUS_BADGES, estimate_wait, generate_token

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
@app.context_processor
def inject_status_badges():
    """Make status badge color mappings available in all templates."""
    return {"status_badges": STATUS_BADGES}


@app.route("/patient")
@role_required("patient")
def patient_dashboard():
    appointments = (
        Appointment.query.filter_by(patient_id=current_user.id)
        .order_by(Appointment.date.desc(), Appointment.id.desc())
        .all()
    )
    return render_template("patient/dashboard.html", appointments=appointments)


# Patient-only: Browse doctors with optional specialization filter
@app.route("/doctors")
@role_required("patient")
def doctors():
    selected_spec = request.args.get("specialization", "").strip()

    # Get sorted list of unique specializations for the dropdown
    specializations = [
        row[0]
        for row in db.session.query(Doctor.specialization)
        .distinct()
        .order_by(Doctor.specialization)
        .all()
    ]

    query = Doctor.query.join(User)
    if selected_spec and selected_spec != "All":
        query = query.filter(Doctor.specialization == selected_spec)

    doctors_list = query.order_by(Doctor.prefix.asc()).all()
    return render_template(
        "doctors.html",
        doctors=doctors_list,
        specializations=specializations,
        selected_spec=selected_spec,
    )


# Patient-only: Book an appointment with a specific doctor
@app.route("/book/<int:doctor_id>", methods=["GET", "POST"])
@role_required("patient")
def book_appointment(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect(url_for("doctors"))

    today = date.today()
    today_str = today.isoformat()

    if request.method == "POST":
        date_str = request.form.get("date", "").strip()
        try:
            appt_date = date.fromisoformat(date_str)
        except ValueError:
            flash("Please choose a valid appointment date.", "danger")
            return render_template("book.html", doctor=doctor, today_str=today_str)

        # (a) Date cannot be in the past
        if appt_date < today:
            flash("Appointment date cannot be in the past.", "danger")
            return render_template("book.html", doctor=doctor, today_str=today_str)

        # (b) Prevent duplicate active booking for the same patient, doctor, and date
        existing_booking = Appointment.query.filter(
            Appointment.patient_id == current_user.id,
            Appointment.doctor_id == doctor.id,
            Appointment.date == appt_date,
            Appointment.status != "Cancelled",
        ).first()
        if existing_booking:
            flash("You already have an appointment with this doctor on that date.", "danger")
            return render_template("book.html", doctor=doctor, today_str=today_str)

        # Generate the next token and save the appointment
        token = generate_token(doctor, appt_date)
        appointment = Appointment(
            patient_id=current_user.id,
            doctor_id=doctor.id,
            date=appt_date,
            token_number=token,
            status="Waiting",
        )
        db.session.add(appointment)
        db.session.commit()

        flash(f"Appointment booked! Your token is {token}.", "success")
        return redirect(url_for("appointment_detail", appointment_id=appointment.id))

    return render_template("book.html", doctor=doctor, today_str=today_str)


# Patient-only: Appointment confirmation and wait estimate page
@app.route("/appointment/<int:appointment_id>")
@role_required("patient")
def appointment_detail(appointment_id):
    appointment = db.session.get(Appointment, appointment_id)
    if not appointment or appointment.patient_id != current_user.id:
        flash("Appointment not found or you do not have access to it.", "danger")
        return redirect(url_for("patient_dashboard"))

    patients_ahead, estimated_wait = estimate_wait(appointment)
    return render_template(
        "appointment_detail.html",
        appointment=appointment,
        patients_ahead=patients_ahead,
        estimated_wait=estimated_wait,
    )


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
