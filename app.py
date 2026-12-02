"""
Smart Hospital Queue Management System (HS07)
Phase 6 (Part A): Input validation, error pages, and access audit.
"""

import csv
from datetime import date, datetime, timedelta
from functools import wraps
import io
import os
import re
import secrets
import socket
import string

from flask import Flask, Response, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from migrate import ensure_schema
from models.database import ActivityLog, Appointment, ConsultRequest, Doctor, User, db
from utils import (
    ACTIVE_QUEUE_STATUSES,
    STANDARD_DEPARTMENTS,
    STATUS_BADGES,
    can_change,
    create_appointment,
    doctor_booked_count,
    doctor_slots_left,
    estimate_wait,
    format_doctor_title,
    generate_token,
    get_admin_report,
    get_admin_stats,
    get_live_doctors_stats,
    log_activity,
    normalize_department,
    report_date_range,
)


def check_doctor_capacity_error(doctor, appt_date):
    """Return an error flash string if doctor has 0 slots left on appt_date, else None."""
    slots_left = doctor_slots_left(doctor, appt_date)
    if slots_left is not None and slots_left <= 0:
        return (
            f"{format_doctor_title(doctor)} is fully booked for {appt_date.isoformat()}. "
            "Please choose another doctor or date."
        )
    return None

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


@app.before_request
def enforce_active_user():
    """Immediately log out any session user whose account was disabled."""
    user_id = session.get("_user_id")
    if not user_id:
        return None
    try:
        user = db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
    if user and not user.is_active:
        logout_user()
        if request.path.startswith("/api/"):
            return jsonify({"error": "This account is disabled."}), 401
        flash("This account is disabled", "danger")
        return redirect(url_for("login"))


@login_manager.unauthorized_handler
def handle_unauthorized():
    """Return 401 JSON for /api/* routes, or redirect browser pages to login."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentication required."}), 401
    flash("Please log in to access this page.", "warning")
    return redirect(url_for("login"))


def get_now_serving_token(doctor_id, appt_date):
    """Return the token of the earliest In Consultation or Called appointment, else None."""
    current_appt = (
        Appointment.query.filter(
            Appointment.doctor_id == doctor_id,
            Appointment.date == appt_date,
            Appointment.status.in_(("In Consultation", "Called")),
        )
        .order_by(Appointment.token_number.asc())
        .first()
    )
    return current_appt.token_number if current_appt else None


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


# Ensure the instance folder exists and create/migrate database tables on startup
os.makedirs(app.instance_path, exist_ok=True)
with app.app_context():
    db.create_all()
    ensure_schema(db)


# Simple email regex for server-side format validation
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(email):
    """Return True if email matches a standard user@domain.tld format."""
    return bool(EMAIL_REGEX.match(email))


def is_valid_phone(phone):
    """Return True if phone consists of exactly 10 ASCII digits."""
    return phone.isascii() and phone.isdigit() and len(phone) == 10


# Home page route
@app.route("/")
def index():
    return render_template("index.html")


# Avoid noisy 404 requests from browsers asking for /favicon.ico
@app.route("/favicon.ico")
def favicon():
    return "", 204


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
        password = request.form.get("password", "").strip()
        confirm_password = request.form.get("confirm_password", "").strip()

        # Validate that no required field is empty
        if not name or not email or not phone or not password or not confirm_password:
            flash("Please fill in all fields.", "danger")
            return render_template("register.html")

        # Validate email format
        if not is_valid_email(email):
            flash("Please enter a valid email address.", "danger")
            return render_template("register.html")

        # Validate phone is exactly 10 digits
        if not is_valid_phone(phone):
            flash("Phone number must be exactly 10 digits.", "danger")
            return render_template("register.html")

        # Validate minimum password length
        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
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

        if not user.is_active:
            flash("This account is disabled", "danger")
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
    """Make status badge colors and transition helper available in templates."""
    return {"status_badges": STATUS_BADGES, "can_change": can_change}


def get_active_departments():
    """Return sorted unique specializations from currently active doctors."""
    return [
        row[0]
        for row in db.session.query(Doctor.specialization)
        .filter(Doctor.is_active.is_(True))
        .distinct()
        .order_by(Doctor.specialization)
        .all()
    ]


def get_all_departments():
    """Return standard departments plus any specialization ever used by a doctor."""
    existing = [
        normalize_department(row[0])
        for row in db.session.query(Doctor.specialization).distinct().all()
        if normalize_department(row[0])
    ]
    ordered = list(STANDARD_DEPARTMENTS)
    extras = sorted({dept for dept in existing if dept not in ordered})
    return ordered + extras


@app.route("/patient")
@role_required("patient")
def patient_dashboard():
    appointments = (
        Appointment.query.filter_by(patient_id=current_user.id)
        .order_by(Appointment.date.desc(), Appointment.id.desc())
        .all()
    )
    consult_requests = (
        ConsultRequest.query.filter_by(patient_id=current_user.id)
        .order_by(ConsultRequest.created_at.desc(), ConsultRequest.id.desc())
        .all()
    )
    all_departments = get_all_departments()
    requested_dept = normalize_department(request.args.get("department", ""))
    selected_request_dept = (
        requested_dept
        if requested_dept in (set(all_departments) | {"Any Department"})
        else ""
    )
    today = date.today()
    active_today_appts = [
        appt
        for appt in appointments
        if appt.date == today and appt.status in ACTIVE_QUEUE_STATUSES
    ]
    active_today_appts.sort(key=lambda a: (a.token_number, a.id))

    active_today_cards = []
    for appt in active_today_appts:
        patients_ahead, estimated_minutes = estimate_wait(appt)
        active_today_cards.append(
            {
                "appt": appt,
                "patients_ahead": patients_ahead,
                "estimated_minutes": estimated_minutes,
            }
        )

    return render_template(
        "patient/dashboard.html",
        appointments=appointments,
        active_today_cards=active_today_cards,
        today_str=today.isoformat(),
        departments=all_departments,
        selected_request_dept=selected_request_dept,
        consult_requests=consult_requests,
    )


# Patient-only: OPD directory grouped by active specialization (department)
@app.route("/opd")
@role_required("patient")
def opd():
    selected_dept = request.args.get("department", "").strip()
    departments = get_active_departments()

    query = Doctor.query.join(User).filter(Doctor.is_active.is_(True))
    if selected_dept and selected_dept != "All":
        query = query.filter(Doctor.specialization == selected_dept)

    doctors_list = query.order_by(Doctor.specialization.asc(), Doctor.prefix.asc()).all()

    # Group matching active doctors by department (specialization)
    doctors_by_dept = {}
    for doc in doctors_list:
        doctors_by_dept.setdefault(doc.specialization, []).append(doc)

    # Count today's Waiting appointments per doctor
    today = date.today()
    waiting_rows = (
        db.session.query(Appointment.doctor_id, db.func.count(Appointment.id))
        .filter(Appointment.date == today, Appointment.status == "Waiting")
        .group_by(Appointment.doctor_id)
        .all()
    )
    waiting_counts = {doc_id: count for doc_id, count in waiting_rows}
    slots_left_map = {doc.id: doctor_slots_left(doc, today) for doc in doctors_list}

    return render_template(
        "opd.html",
        departments=departments,
        selected_dept=selected_dept,
        doctors_by_dept=doctors_by_dept,
        waiting_counts=waiting_counts,
        slots_left_map=slots_left_map,
        has_is_paused=hasattr(Doctor, "is_paused"),
    )


# Patient-only: Submit a department doctor-assignment request
@app.route("/request-doctor", methods=["POST"])
@role_required("patient")
def request_doctor():
    department = normalize_department(request.form.get("department", ""))
    symptoms = request.form.get("symptoms", "").strip()

    allowed_departments = set(get_all_departments()) | {"Any Department"}
    if not department or department not in allowed_departments:
        flash("Please select a valid department.", "danger")
        return redirect(url_for("patient_dashboard"))

    if len(symptoms) < 10 or len(symptoms) > 300:
        flash("Please describe your symptoms in 10 to 300 characters.", "danger")
        return redirect(url_for("patient_dashboard"))

    # Block a second Pending request by the same patient in the same department
    existing_pending = ConsultRequest.query.filter_by(
        patient_id=current_user.id,
        department=department,
        status="Pending",
    ).first()
    if existing_pending:
        flash(f"You already have a pending doctor request for {department}.", "danger")
        return redirect(url_for("patient_dashboard"))

    new_req = ConsultRequest(
        patient_id=current_user.id,
        department=department,
        symptoms=symptoms,
        status="Pending",
    )
    db.session.add(new_req)
    db.session.commit()

    flash("Request sent. The hospital will assign you a doctor.", "success")
    return redirect(url_for("patient_dashboard"))


# Patient-only: Browse doctors with optional specialization filter
@app.route("/doctors")
@role_required("patient")
def doctors():
    selected_spec = request.args.get("specialization", "").strip()

    # Get sorted list of unique specializations from active doctors
    specializations = get_active_departments()

    query = Doctor.query.join(User).filter(Doctor.is_active.is_(True))
    if selected_spec and selected_spec != "All":
        query = query.filter(Doctor.specialization == selected_spec)

    doctors_list = query.order_by(Doctor.prefix.asc()).all()
    today = date.today()
    slots_left_map = {doc.id: doctor_slots_left(doc, today) for doc in doctors_list}
    return render_template(
        "doctors.html",
        doctors=doctors_list,
        specializations=specializations,
        selected_spec=selected_spec,
        slots_left_map=slots_left_map,
    )


# Patient-only: Book an appointment with a specific doctor
@app.route("/book/<int:doctor_id>", methods=["GET", "POST"])
@role_required("patient")
def book_appointment(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor or not doctor.is_active:
        flash("Doctor not found or currently inactive.", "danger")
        return redirect(url_for("doctors"))

    today = date.today()
    today_str = today.isoformat()

    if request.method == "POST":
        date_str = request.form.get("date", "").strip()
        symptoms = request.form.get("symptoms", "").strip()

        if len(symptoms) > 300:
            flash("Symptoms must be 300 characters or fewer.", "danger")
            return render_template("book.html", doctor=doctor, today_str=today_str)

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

        full_error = check_doctor_capacity_error(doctor, appt_date)
        if full_error:
            flash(full_error, "danger")
            return render_template("book.html", doctor=doctor, today_str=today_str)

        # Generate the next token safely and save the appointment
        appointment = create_appointment(
            patient_id=current_user.id,
            doctor=doctor,
            date=appt_date,
            status="Waiting",
            department=doctor.specialization,
            symptoms=symptoms or None,
        )

        flash(f"Appointment booked! Your token is {appointment.token_number}.", "success")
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
    now_serving = get_now_serving_token(appointment.doctor_id, appointment.date)
    assigned_from_request = (
        ConsultRequest.query.filter_by(appointment_id=appointment.id).first() is not None
    )
    return render_template(
        "appointment_detail.html",
        appointment=appointment,
        patients_ahead=patients_ahead,
        estimated_wait=estimated_wait,
        now_serving=now_serving,
        assigned_from_request=assigned_from_request,
    )


# Patient-only: Cancel own Waiting appointment (never reuses token number)
@app.route("/appointment/<int:appointment_id>/cancel", methods=["POST"])
@role_required("patient")
def cancel_appointment(appointment_id):
    appointment = db.session.get(Appointment, appointment_id)
    if not appointment or appointment.patient_id != current_user.id:
        flash("Appointment not found or you do not have access to it.", "danger")
        return redirect(url_for("patient_dashboard"))

    if appointment.status != "Waiting" or not can_change(appointment.status, "Cancelled"):
        flash(
            f"Only Waiting bookings can be cancelled (current status: {appointment.status}).",
            "danger",
        )
        return redirect(url_for("appointment_detail", appointment_id=appointment.id))

    appointment.status = "Cancelled"
    db.session.commit()
    log_activity("Cancel Appointment", f"Cancelled token {appointment.token_number}")
    flash("Booking cancelled", "info")
    return redirect(url_for("patient_dashboard"))


# Patient-only: Live queue tracking page for a doctor
@app.route("/queue/<int:doctor_id>")
@role_required("patient")
def live_queue(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect(url_for("doctors"))

    date_str = request.args.get("date", "").strip()
    try:
        appt_date = date.fromisoformat(date_str) if date_str else date.today()
    except ValueError:
        appt_date = date.today()

    return render_template(
        "queue.html",
        doctor=doctor,
        today_str=appt_date.isoformat(),
    )


# API: Live queue JSON for a doctor on a given date (default today)
@app.route("/api/queue/<int:doctor_id>")
@login_required
def api_queue(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({"error": "Doctor not found."}), 404

    date_str = request.args.get("date", "").strip()
    try:
        appt_date = date.fromisoformat(date_str) if date_str else date.today()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400

    appointments = (
        Appointment.query.filter_by(doctor_id=doctor.id, date=appt_date)
        .order_by(Appointment.token_number.asc())
        .all()
    )

    now_serving = get_now_serving_token(doctor.id, appt_date)
    waiting_count = sum(1 for appt in appointments if appt.status == "Waiting")

    # Build queue list using tokens and statuses only (never expose other patients' names/emails)
    queue_items = [
        {
            "token": appt.token_number,
            "status": appt.status,
            "is_mine": appt.patient_id == current_user.id,
        }
        for appt in appointments
    ]

    # Add position and estimated wait only for logged-in patients with an active appointment
    my_position = None
    my_wait_minutes = None
    if current_user.role == "patient":
        my_appt = next(
            (
                appt
                for appt in appointments
                if appt.patient_id == current_user.id and appt.status in ACTIVE_QUEUE_STATUSES
            ),
            None,
        )
        if my_appt:
            patients_ahead, my_wait_minutes = estimate_wait(my_appt)
            my_position = patients_ahead + 1

    return jsonify(
        {
            "doctor_name": doctor.user.name,
            "specialization": doctor.specialization,
            "room_no": doctor.room_no,
            "date": appt_date.isoformat(),
            "is_paused": doctor.is_paused,
            "now_serving": now_serving,
            "waiting_count": waiting_count,
            "queue": queue_items,
            "my_position": my_position,
            "my_wait_minutes": my_wait_minutes,
        }
    )


# API: Status JSON for one appointment (owner patient only, else 403)
@app.route("/api/appointment/<int:appointment_id>/status")
@login_required
def api_appointment_status(appointment_id):
    appointment = db.session.get(Appointment, appointment_id)
    if (
        current_user.role != "patient"
        or not appointment
        or appointment.patient_id != current_user.id
    ):
        return jsonify({"error": "Access denied."}), 403

    patients_ahead, estimated_minutes = estimate_wait(appointment)
    now_serving = get_now_serving_token(appointment.doctor_id, appointment.date)

    return jsonify(
        {
            "token": appointment.token_number,
            "status": appointment.status,
            "patients_ahead": patients_ahead,
            "estimated_minutes": estimated_minutes,
            "now_serving": now_serving,
            "time_limit_minutes": appointment.time_limit_minutes,
        }
    )


# API: Logged-in patient's own consultation requests (patient only)
@app.route("/api/my/requests")
@login_required
def api_my_requests():
    if current_user.role != "patient":
        return jsonify({"error": "Access denied."}), 403

    reqs = (
        ConsultRequest.query.filter_by(patient_id=current_user.id)
        .order_by(ConsultRequest.created_at.desc(), ConsultRequest.id.desc())
        .all()
    )
    return jsonify(
        {
            "requests": [
                {
                    "id": req.id,
                    "department": req.department,
                    "status": req.status,
                    "admin_note": req.admin_note,
                    "token": req.appointment.token_number if req.appointment else None,
                }
                for req in reqs
            ]
        }
    )


def can_manage_doctor_queue(doctor_id):
    """Return True if the logged-in doctor (own queue) or receptionist may act."""
    if current_user.role == "receptionist":
        return True
    if current_user.role == "doctor" and current_user.doctor_profile:
        return current_user.doctor_profile.id == doctor_id
    return False


# Queue Control: Call the earliest Waiting patient for a doctor today
@app.route("/queue/call-next/<int:doctor_id>", methods=["POST"])
@login_required
def call_next_patient(doctor_id):
    if not can_manage_doctor_queue(doctor_id):
        flash("Access denied. You do not have permission to call the next patient.", "danger")
        return redirect_to_dashboard(current_user.role)

    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect_to_dashboard(current_user.role)

    if doctor.is_paused:
        flash(f"{doctor.user.name} is currently on a break. Resume before calling the next patient.", "danger")
        return redirect_to_dashboard(current_user.role)

    today = date.today()

    # Refuse if this doctor already has a Called or In Consultation patient today
    active_appt = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.date == today,
        Appointment.status.in_(("Called", "In Consultation")),
    ).first()
    if active_appt:
        flash(
            f"Cannot call next: {active_appt.token_number} is currently {active_appt.status}.",
            "danger",
        )
        return redirect_to_dashboard(current_user.role)

    # Pick the earliest Waiting appointment by token number
    next_appt = (
        Appointment.query.filter_by(doctor_id=doctor.id, date=today, status="Waiting")
        .order_by(Appointment.token_number.asc())
        .first()
    )
    if not next_appt:
        flash("No patients waiting", "info")
        return redirect_to_dashboard(current_user.role)

    if not can_change(next_appt.status, "Called"):
        flash("Cannot update this appointment to Called.", "danger")
        return redirect_to_dashboard(current_user.role)

    next_appt.status = "Called"
    next_appt.called_at = datetime.now()
    db.session.commit()
    flash(f"Called token {next_appt.token_number} ({next_appt.patient.name}).", "success")
    return redirect_to_dashboard(current_user.role)


# Queue Control: Update an appointment status with server-side transition checks
@app.route("/queue/update-status/<int:appointment_id>", methods=["POST"])
@login_required
def update_appointment_status(appointment_id):
    if current_user.role not in ("doctor", "receptionist"):
        flash("Access denied. You do not have permission to update queue status.", "danger")
        return redirect_to_dashboard(current_user.role)

    appointment = db.session.get(Appointment, appointment_id)
    if not appointment:
        flash("Appointment not found.", "danger")
        return redirect_to_dashboard(current_user.role)

    if not can_manage_doctor_queue(appointment.doctor_id):
        flash("Access denied. You can only update your own appointments.", "danger")
        return redirect_to_dashboard(current_user.role)

    new_status = request.form.get("new_status", "").strip()
    if not can_change(appointment.status, new_status):
        flash(
            f"Invalid status change from {appointment.status} to {new_status or 'empty'}.",
            "danger",
        )
        return redirect_to_dashboard(current_user.role)

    appointment.status = new_status
    auto_called_token = None
    if new_status == "Called":
        appointment.called_at = datetime.now()
    elif new_status == "Completed":
        appointment.completed_at = datetime.now()
        doc = appointment.doctor
        # Auto-call earliest Waiting patient if enabled and doctor is not paused
        if doc and doc.auto_call_next and not doc.is_paused:
            other_active = Appointment.query.filter(
                Appointment.doctor_id == doc.id,
                Appointment.date == appointment.date,
                Appointment.id != appointment.id,
                Appointment.status.in_(("Called", "In Consultation")),
            ).first()
            if not other_active:
                next_waiting = (
                    Appointment.query.filter_by(
                        doctor_id=doc.id,
                        date=appointment.date,
                        status="Waiting",
                    )
                    .order_by(Appointment.token_number.asc())
                    .first()
                )
                if next_waiting and can_change(next_waiting.status, "Called"):
                    next_waiting.status = "Called"
                    next_waiting.called_at = datetime.now()
                    auto_called_token = next_waiting.token_number

    db.session.commit()
    if new_status == "Cancelled":
        log_activity("Cancel Appointment", f"Cancelled token {appointment.token_number}")
    if auto_called_token:
        flash(
            f"Token {appointment.token_number} updated to Completed. Auto-calling {auto_called_token}.",
            "success",
        )
    else:
        flash(f"Token {appointment.token_number} updated to {new_status}.", "success")
    return redirect_to_dashboard(current_user.role)


# Doctor-only: Toggle break (pause/resume) status for the logged-in doctor
@app.route("/doctor/toggle-pause", methods=["POST"])
@role_required("doctor")
def toggle_doctor_pause():
    doctor = current_user.doctor_profile
    if not doctor:
        flash("Doctor profile not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    doctor.is_paused = not doctor.is_paused
    doctor.paused_at = datetime.now() if doctor.is_paused else None
    db.session.commit()
    log_activity(
        "Doctor Pause" if doctor.is_paused else "Doctor Resume",
        f"{doctor.user.name} {'paused queue' if doctor.is_paused else 'resumed queue'}",
    )

    if doctor.is_paused:
        flash("You are on a break", "warning")
    else:
        flash("You are back", "success")
    return redirect(url_for("doctor_dashboard"))


# Doctor-only: Consult a specific Waiting patient (in or out of order)
@app.route("/queue/consult/<int:appointment_id>", methods=["POST"])
@login_required
def consult_patient(appointment_id):
    if current_user.role != "doctor" or not current_user.doctor_profile:
        flash("Access denied. Only the assigned doctor can consult a specific patient.", "danger")
        return redirect_to_dashboard(current_user.role)

    appointment = db.session.get(Appointment, appointment_id)
    if not appointment:
        flash("Appointment not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    doctor = current_user.doctor_profile
    if appointment.doctor_id != doctor.id:
        flash("Access denied. You can only consult your own patients.", "danger")
        return redirect(url_for("doctor_dashboard"))

    if doctor.is_paused:
        flash("You are on a break. Resume before calling a patient.", "danger")
        return redirect(url_for("doctor_dashboard"))

    today = date.today()
    if appointment.date != today:
        flash("Only today's appointments can be consulted.", "danger")
        return redirect(url_for("doctor_dashboard"))

    active_appt = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.date == today,
        Appointment.status.in_(("Called", "In Consultation")),
    ).first()
    if active_appt:
        flash(
            f"Cannot call {appointment.token_number}: {active_appt.token_number} is currently {active_appt.status}.",
            "danger",
        )
        return redirect(url_for("doctor_dashboard"))

    if appointment.status != "Waiting" or not can_change(appointment.status, "Called"):
        flash(f"Only Waiting appointments can be called (current: {appointment.status}).", "danger")
        return redirect(url_for("doctor_dashboard"))

    appointment.status = "Called"
    appointment.called_at = datetime.now()
    db.session.commit()

    flash(f"Calling {appointment.token_number}", "success")
    return redirect(url_for("doctor_dashboard"))


# Doctor-only: Toggle auto-call next after consultation completion
@app.route("/doctor/toggle-auto-call", methods=["POST"])
@role_required("doctor")
def toggle_auto_call():
    doctor = current_user.doctor_profile
    if not doctor:
        flash("Doctor profile not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    doctor.auto_call_next = not doctor.auto_call_next
    db.session.commit()

    if doctor.auto_call_next:
        flash("Auto-call next enabled.", "success")
    else:
        flash("Auto-call next turned off.", "info")
    return redirect(url_for("doctor_dashboard"))


# Doctor-only: Set own daily patient limit (1 to 200)
@app.route("/doctor/set-daily-limit", methods=["POST"])
@role_required("doctor")
def set_doctor_daily_limit():
    doctor = current_user.doctor_profile
    if not doctor:
        flash("Doctor profile not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    raw_limit = request.form.get("max_patients_per_day", "").strip()
    try:
        daily_limit = int(raw_limit)
        if daily_limit < 1 or daily_limit > 200:
            raise ValueError
    except ValueError:
        flash("Daily patient limit must be between 1 and 200.", "danger")
        return redirect(url_for("doctor_dashboard"))

    doctor.max_patients_per_day = daily_limit
    db.session.commit()
    log_activity("Change Daily Limit", f"{doctor.user.name} daily limit set to {daily_limit}")
    flash(f"Daily patient limit set to {daily_limit}.", "success")
    return redirect(url_for("doctor_dashboard"))


# Doctor-only: Set consultation time limit on a Called or In Consultation appointment
@app.route("/queue/set-limit/<int:appointment_id>", methods=["POST"])
@login_required
def set_consultation_limit(appointment_id):
    if current_user.role != "doctor" or not current_user.doctor_profile:
        flash("Access denied. Only the assigned doctor can set a consultation limit.", "danger")
        return redirect_to_dashboard(current_user.role)

    appointment = db.session.get(Appointment, appointment_id)
    if not appointment:
        flash("Appointment not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    if appointment.doctor_id != current_user.doctor_profile.id:
        flash("Access denied. You can only manage your own appointments.", "danger")
        return redirect(url_for("doctor_dashboard"))

    if appointment.status not in ("Called", "In Consultation"):
        flash("Time limit can only be set for a Called or In Consultation patient.", "danger")
        return redirect(url_for("doctor_dashboard"))

    raw_limit = request.form.get("time_limit_minutes", "").strip()
    try:
        limit_minutes = int(raw_limit)
        if limit_minutes not in (5, 10, 15, 20, 30):
            raise ValueError
    except ValueError:
        flash("Please select a valid time limit (5, 10, 15, 20, or 30 minutes).", "danger")
        return redirect(url_for("doctor_dashboard"))

    appointment.time_limit_minutes = limit_minutes
    db.session.commit()
    flash(f"Consultation time limit set to {limit_minutes} minutes.", "success")
    return redirect(url_for("doctor_dashboard"))


# Doctor-only: Save private doctor notes for an appointment (never exposed to patients)
@app.route("/queue/notes/<int:appointment_id>", methods=["POST"])
@login_required
def save_doctor_notes(appointment_id):
    if current_user.role != "doctor" or not current_user.doctor_profile:
        flash("Access denied. Only the assigned doctor can save consultation notes.", "danger")
        return redirect_to_dashboard(current_user.role)

    appointment = db.session.get(Appointment, appointment_id)
    if not appointment:
        flash("Appointment not found.", "danger")
        return redirect(url_for("doctor_dashboard"))

    if appointment.doctor_id != current_user.doctor_profile.id:
        flash("Access denied. You can only edit notes for your own appointments.", "danger")
        return redirect(url_for("doctor_dashboard"))

    notes = request.form.get("doctor_notes", "").strip()
    if len(notes) > 1000:
        flash("Doctor notes must be 1000 characters or fewer.", "danger")
        return redirect(url_for("doctor_dashboard"))

    appointment.doctor_notes = notes or None
    db.session.commit()
    flash("Doctor notes saved.", "success")
    return redirect(url_for("doctor_dashboard"))


@app.route("/doctor")
@role_required("doctor")
def doctor_dashboard():
    doctor = current_user.doctor_profile
    today = date.today()
    appointments = []
    current_patient = None

    if doctor:
        appointments = (
            Appointment.query.filter_by(doctor_id=doctor.id, date=today)
            .order_by(Appointment.token_number.asc())
            .all()
        )
        current_patient = next(
            (appt for appt in appointments if appt.status in ("Called", "In Consultation")),
            None,
        )

    seen_count = sum(1 for appt in appointments if appt.status == "Completed")
    in_room_count = sum(1 for appt in appointments if appt.status in ("Called", "In Consultation"))
    waiting_appts = [appt for appt in appointments if appt.status == "Waiting"]
    waiting_count = len(waiting_appts)
    skipped_appts = [appt for appt in appointments if appt.status == "Skipped"]
    cancelled_count = sum(1 for appt in appointments if appt.status == "Cancelled")

    total_count = len(appointments)
    progress_pct = round((seen_count / total_count) * 100) if total_count > 0 else 0
    next_up = waiting_appts[0] if waiting_appts else None

    remaining_count = in_room_count + waiting_count
    if doctor and remaining_count > 0:
        finish_dt = datetime.now() + timedelta(minutes=remaining_count * doctor.avg_consult_minutes)
        estimated_finish = finish_dt.strftime("%I:%M %p").lstrip("0")
    else:
        estimated_finish = None

    queue_summary = {
        "seen": seen_count,
        "in_room": in_room_count,
        "waiting": waiting_count,
        "skipped": len(skipped_appts),
        "cancelled": cancelled_count,
        "total": total_count,
        "progress_pct": progress_pct,
        "estimated_finish": estimated_finish,
    }

    booked_today = doctor_booked_count(doctor, today) if doctor else 0

    return render_template(
        "doctor/dashboard.html",
        doctor=doctor,
        appointments=appointments,
        current_patient=current_patient,
        queue_summary=queue_summary,
        next_up=next_up,
        skipped_appts=skipped_appts,
        booked_today=booked_today,
        today_str=today.isoformat(),
    )


@app.route("/reception")
@role_required("receptionist")
def receptionist_dashboard():
    today = date.today()
    doctors_list = Doctor.query.join(User).order_by(Doctor.prefix.asc()).all()
    active_doctors = [doc for doc in doctors_list if doc.is_active]
    today_appts = (
        Appointment.query.filter_by(date=today)
        .order_by(Appointment.token_number.asc())
        .all()
    )

    # Group today's appointments by doctor_id so each doctor section renders cleanly
    appointments_by_doctor = {doc.id: [] for doc in doctors_list}
    for appt in today_appts:
        appointments_by_doctor.setdefault(appt.doctor_id, []).append(appt)

    return render_template(
        "receptionist/dashboard.html",
        doctors=doctors_list,
        active_doctors=active_doctors,
        appointments_by_doctor=appointments_by_doctor,
        today_str=today.isoformat(),
    )


# Receptionist-only: Register a walk-in patient and issue a token for today
@app.route("/reception/walk-in", methods=["POST"])
@role_required("receptionist")
def add_walkin():
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    doctor_id_raw = request.form.get("doctor_id", "").strip()

    if not name or not phone or not doctor_id_raw:
        flash("Please fill in patient name, phone, and doctor.", "danger")
        return redirect(url_for("receptionist_dashboard"))

    if not is_valid_phone(phone):
        flash("Phone number must be exactly 10 digits.", "danger")
        return redirect(url_for("receptionist_dashboard"))

    try:
        doctor = db.session.get(Doctor, int(doctor_id_raw))
    except ValueError:
        doctor = None

    if not doctor or not doctor.is_active:
        flash("Selected doctor is unavailable.", "danger")
        return redirect(url_for("receptionist_dashboard"))

    today = date.today()
    patient = User.query.filter_by(phone=phone, role="patient").first()

    # Block if an existing patient already has an active booking with this doctor today
    if patient:
        active_booking = Appointment.query.filter(
            Appointment.patient_id == patient.id,
            Appointment.doctor_id == doctor.id,
            Appointment.date == today,
            Appointment.status.in_(ACTIVE_QUEUE_STATUSES),
        ).first()
        if active_booking:
            flash("This patient already has an active booking with that doctor today.", "danger")
            return redirect(url_for("receptionist_dashboard"))

    full_error = check_doctor_capacity_error(doctor, today)
    if full_error:
        flash(full_error, "danger")
        return redirect(url_for("receptionist_dashboard"))

    # Create walk-in patient account only after capacity and duplicate checks pass
    if not patient:
        patient = User(
            name=name,
            email=f"walkin_{phone}@hospital.local",
            phone=phone,
            role="patient",
        )
        patient.set_password(secrets.token_urlsafe(12))
        db.session.add(patient)
        db.session.commit()

    appt = create_appointment(
        patient_id=patient.id,
        doctor=doctor,
        date=today,
        status="Waiting",
        department=doctor.specialization,
    )

    flash(f"Walk-in added: {appt.token_number}", "success")
    return redirect(url_for("receptionist_dashboard"))


@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    today = date.today()
    now = datetime.now()
    stats = get_admin_stats(today)
    live_doctors = get_live_doctors_stats(today)
    doctors_list = Doctor.query.join(User).order_by(Doctor.prefix.asc()).all()
    active_doctors = [doc for doc in doctors_list if doc.is_active]
    waiting_counts = {item["doctor_id"]: item["waiting_count"] for item in live_doctors["doctors"]}
    booked_counts = {doc.id: doctor_booked_count(doc, today) for doc in doctors_list}
    users_list = User.query.order_by(User.id.asc()).all()

    # Pending and recent history of ConsultRequests
    pending_raw = (
        ConsultRequest.query.filter_by(status="Pending")
        .order_by(ConsultRequest.created_at.asc(), ConsultRequest.id.asc())
        .all()
    )
    pending_requests = []
    pending_patient_ids = set()
    for req in pending_raw:
        wait_mins = max(0, round((now - req.created_at).total_seconds() / 60)) if req.created_at else 0
        dept_doctors = [d for d in active_doctors if d.specialization == req.department]
        no_active_in_dept = (req.department == "Any Department") or (len(dept_doctors) == 0)

        docs_by_dept = {}
        for doc in active_doctors:
            docs_by_dept.setdefault(doc.specialization, []).append(doc)

        grouped_doctors = []
        if dept_doctors:
            grouped_doctors.append((req.department, dept_doctors))
        for dept_name in sorted(docs_by_dept.keys()):
            if dept_name != req.department:
                grouped_doctors.append((dept_name, docs_by_dept[dept_name]))

        pending_requests.append(
            {
                "req": req,
                "wait_minutes": wait_mins,
                "is_overdue": wait_mins > 15,
                "no_active_in_dept": no_active_in_dept,
                "grouped_doctors": grouped_doctors,
            }
        )
        pending_patient_ids.add(req.patient_id)

    history_requests = (
        ConsultRequest.query.filter(ConsultRequest.status.in_(("Assigned", "Rejected")))
        .order_by(ConsultRequest.created_at.desc(), ConsultRequest.id.desc())
        .limit(20)
        .all()
    )

    # Patients directory with today's status and last 5 appointments
    patient_users = [u for u in users_list if u.role == "patient"]
    all_appts = (
        Appointment.query.order_by(Appointment.date.desc(), Appointment.id.desc()).all()
    )
    appts_by_patient = {}
    for appt in all_appts:
        appts_by_patient.setdefault(appt.patient_id, []).append(appt)

    patients_rows = []
    for p_user in patient_users:
        p_appts = appts_by_patient.get(p_user.id, [])
        today_appts = [a for a in p_appts if a.date == today]
        today_active = next(
            (a for a in today_appts if a.status in ACTIVE_QUEUE_STATUSES),
            today_appts[0] if today_appts else None,
        )

        if today_active is None or today_active.status == "Cancelled":
            bucket = "none"
        elif today_active.status == "Waiting":
            bucket = "waiting"
        elif today_active.status in ("Called", "In Consultation"):
            bucket = "in_room"
        elif today_active.status == "Completed":
            bucket = "completed"
        else:
            bucket = "other"

        patients_rows.append(
            {
                "user": p_user,
                "today_appt": today_active,
                "bucket": bucket,
                "has_pending_request": (today_active is None or today_active.status == "Cancelled")
                and (p_user.id in pending_patient_ids),
                "last_5": p_appts[:5],
            }
        )

    # Per-doctor aggregate stats (today booked, total seen ever, average real consult minutes)
    doctor_stats = {}
    for doc in doctors_list:
        doc_all = [a for a in all_appts if a.doctor_id == doc.id]
        total_seen_ever = sum(1 for a in doc_all if a.status == "Completed")
        real_durations = [
            (a.completed_at - a.called_at).total_seconds() / 60.0
            for a in doc_all
            if a.status == "Completed"
            and a.called_at is not None
            and a.completed_at is not None
            and a.completed_at >= a.called_at
        ]
        avg_real_consult = (
            round(sum(real_durations) / len(real_durations), 1)
            if real_durations
            else None
        )
        doctor_stats[doc.id] = {
            "booked_today": booked_counts.get(doc.id, 0),
            "total_seen_ever": total_seen_ever,
            "avg_real_consult_minutes": avg_real_consult,
        }

    # Departments overview card (all standard + historical departments)
    all_depts = get_all_departments()
    department_summary = []
    for dept in all_depts:
        dept_active_docs = [d for d in active_doctors if d.specialization == dept]
        dept_waiting = sum(waiting_counts.get(d.id, 0) for d in dept_active_docs)
        department_summary.append(
            {
                "name": dept,
                "active_count": len(dept_active_docs),
                "waiting_today": dept_waiting,
            }
        )

    activity_logs = (
        ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(100)
        .all()
    )
    activity_actions = sorted({entry.action for entry in activity_logs})
    initial_report = get_admin_report("today", today)

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        alerts=stats["alerts"],
        initial_report=initial_report,
        live_doctors=live_doctors,
        doctors=doctors_list,
        doctor_stats=doctor_stats,
        active_doctors=active_doctors,
        waiting_counts=waiting_counts,
        booked_counts=booked_counts,
        department_options=all_depts,
        department_summary=department_summary,
        users=users_list,
        pending_requests=pending_requests,
        history_requests=history_requests,
        patients_rows=patients_rows,
        activity_logs=activity_logs,
        activity_actions=activity_actions,
        today_str=today.isoformat(),
    )


# API: Today's hospital queue statistics (admin only)
@app.route("/api/admin/stats")
@login_required
def api_admin_stats():
    if current_user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    return jsonify(get_admin_stats(date.today()))


# API: Live doctor cards & summary counts (admin only, no patient names)
@app.route("/api/admin/doctors")
@login_required
def api_admin_doctors():
    if current_user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    return jsonify(get_live_doctors_stats(date.today()))


# API: Admin report counts JSON for today / 7d / 30d (admin only, no patient names)
@app.route("/api/admin/report")
@login_required
def api_admin_report():
    if current_user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    range_key = request.args.get("range", "today").strip()
    return jsonify(get_admin_report(range_key, date.today()))


# Admin-only: Export report CSV for today / 7d / 30d (no patient names, phones, or symptoms)
@app.route("/admin/report.csv")
@role_required("admin")
def admin_report_csv():
    range_key = request.args.get("range", "today").strip()
    norm_key, start_date, end_date = report_date_range(range_key, date.today())
    appts = (
        Appointment.query.filter(
            Appointment.date >= start_date,
            Appointment.date <= end_date,
        )
        .order_by(Appointment.date.asc(), Appointment.token_number.asc())
        .all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Token", "Doctor", "Department", "Status", "Created", "Called", "Completed"])
    for appt in appts:
        writer.writerow(
            [
                appt.date.isoformat(),
                appt.token_number,
                appt.doctor.user.name if appt.doctor and appt.doctor.user else "",
                appt.department or (appt.doctor.specialization if appt.doctor else ""),
                appt.status,
                appt.created_at.strftime("%Y-%m-%d %H:%M") if appt.created_at else "",
                appt.called_at.strftime("%Y-%m-%d %H:%M") if appt.called_at else "",
                appt.completed_at.strftime("%Y-%m-%d %H:%M") if appt.completed_at else "",
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=hospital_report_{norm_key}.csv"},
    )


# Admin-only: Export last 100 activity log entries as CSV
@app.route("/admin/activity.csv")
@role_required("admin")
def admin_activity_csv():
    logs = (
        ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(100)
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Time", "Who", "Role", "Action", "Details"])
    for entry in logs:
        writer.writerow(
            [
                entry.created_at.strftime("%Y-%m-%d %H:%M:%S") if entry.created_at else "",
                entry.user.name if entry.user else "System",
                entry.role,
                entry.action,
                entry.details,
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=activity_log.csv"},
    )


# Admin-only: Assign a Pending ConsultRequest to an active doctor and create an Appointment
@app.route("/admin/requests/<int:req_id>/assign", methods=["POST"])
@role_required("admin")
def admin_assign_request(req_id):
    consult_req = db.session.get(ConsultRequest, req_id)
    if not consult_req or consult_req.status != "Pending":
        flash("Request not found or no longer pending.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    doctor_id_raw = request.form.get("doctor_id", "").strip()
    date_str = request.form.get("date", "").strip() or date.today().isoformat()

    try:
        doctor = db.session.get(Doctor, int(doctor_id_raw))
    except ValueError:
        doctor = None

    if not doctor or not doctor.is_active:
        flash("Selected doctor is invalid or inactive.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    try:
        appt_date = date.fromisoformat(date_str)
    except ValueError:
        flash("Please choose a valid appointment date.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    if appt_date < date.today():
        flash("Appointment date cannot be in the past.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    existing_booking = Appointment.query.filter(
        Appointment.patient_id == consult_req.patient_id,
        Appointment.doctor_id == doctor.id,
        Appointment.date == appt_date,
        Appointment.status != "Cancelled",
    ).first()
    if existing_booking:
        flash("This patient already has an active booking with that doctor on that date.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    full_error = check_doctor_capacity_error(doctor, appt_date)
    if full_error:
        flash(full_error, "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    new_appt = create_appointment(
        patient_id=consult_req.patient_id,
        doctor=doctor,
        date=appt_date,
        status="Waiting",
        department=consult_req.department,
        symptoms=consult_req.symptoms,
    )

    consult_req.status = "Assigned"
    consult_req.appointment_id = new_appt.id
    db.session.commit()
    log_activity(
        "Assign Request",
        f"Assigned token {new_appt.token_number} to {consult_req.patient.name} ({doctor.user.name})",
    )

    flash(f"Assigned token {new_appt.token_number} to {consult_req.patient.name}.", "success")
    return redirect(url_for("admin_dashboard") + "#tab-requests")


# Admin-only: Reject a Pending ConsultRequest with optional reason
@app.route("/admin/requests/<int:req_id>/reject", methods=["POST"])
@role_required("admin")
def admin_reject_request(req_id):
    consult_req = db.session.get(ConsultRequest, req_id)
    if not consult_req or consult_req.status != "Pending":
        flash("Request not found or no longer pending.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    admin_note = request.form.get("admin_note", "").strip()
    if len(admin_note) > 300:
        flash("Rejection reason must be 300 characters or fewer.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-requests")

    consult_req.status = "Rejected"
    consult_req.admin_note = admin_note or None
    db.session.commit()
    log_activity(
        "Reject Request",
        f"Rejected {consult_req.department} request for {consult_req.patient.name}",
    )

    flash("Request rejected.", "info")
    return redirect(url_for("admin_dashboard") + "#tab-requests")


# Admin-only: Reassign a Waiting appointment (today or later) to another active doctor
@app.route("/admin/appointments/<int:appointment_id>/reassign", methods=["POST"])
@role_required("admin")
def admin_reassign_appointment(appointment_id):
    old_appt = db.session.get(Appointment, appointment_id)
    if not old_appt:
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    if old_appt.status != "Waiting" or old_appt.date < date.today():
        flash("Only Waiting appointments for today or later can be reassigned.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    new_doctor_raw = request.form.get("doctor_id", "").strip()
    try:
        new_doctor = db.session.get(Doctor, int(new_doctor_raw))
    except ValueError:
        new_doctor = None

    if not new_doctor or not new_doctor.is_active:
        flash("Selected doctor is invalid or inactive.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    if new_doctor.id == old_appt.doctor_id:
        flash("Please choose a different doctor to reassign.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    existing_booking = Appointment.query.filter(
        Appointment.patient_id == old_appt.patient_id,
        Appointment.doctor_id == new_doctor.id,
        Appointment.date == old_appt.date,
        Appointment.status != "Cancelled",
    ).first()
    if existing_booking:
        flash("Patient already has an active booking with the selected doctor on that date.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    full_error = check_doctor_capacity_error(new_doctor, old_appt.date)
    if full_error:
        flash(full_error, "danger")
        return redirect(url_for("admin_dashboard") + "#tab-patients")

    old_token = old_appt.token_number
    new_appt = create_appointment(
        patient_id=old_appt.patient_id,
        doctor=new_doctor,
        date=old_appt.date,
        status="Waiting",
        department=old_appt.department or new_doctor.specialization,
        symptoms=old_appt.symptoms,
    )
    old_appt.status = "Cancelled"
    db.session.commit()
    log_activity(
        "Reassign Appointment",
        f"Moved {old_token} to {new_appt.token_number} ({new_doctor.user.name})",
    )

    flash(f"Moved {old_token} to {new_appt.token_number}.", "success")
    return redirect(url_for("admin_dashboard") + "#tab-patients")


ALLOWED_ADMIN_OVERRIDE_FROM = ("Waiting", "Called", "In Consultation", "Skipped")


def _apply_admin_appointment_override(appointment_id, target_status):
    """Shared handler for admin discharge (Completed) and cancel (Cancelled) overrides."""
    appt = db.session.get(Appointment, appointment_id)
    if not appt:
        flash("Appointment not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#patients")

    if appt.status not in ALLOWED_ADMIN_OVERRIDE_FROM:
        flash(
            f"Cannot override appointment {appt.token_number}: status is already {appt.status}.",
            "danger",
        )
        return redirect(url_for("admin_dashboard") + "#patients")

    reason = request.form.get("reason", "").strip()
    if len(reason) < 5 or len(reason) > 200:
        flash("Please enter a reason between 5 and 200 characters.", "danger")
        return redirect(url_for("admin_dashboard") + "#patients")

    old_status = appt.status
    now = datetime.now()
    doc_name = appt.doctor.user.name if appt.doctor and appt.doctor.user else "Unknown"

    if target_status == "Completed":
        if appt.called_at is None:
            appt.called_at = now
        appt.completed_at = now
        appt.status = "Completed"
        appt.admin_override_note = f"Marked discharged by admin: {reason}"
        appt.admin_override_at = now
        action_name = "appointment_discharged"
        flash_msg = f"{appt.token_number} marked as Completed"
        flash_cat = "success"
    else:
        appt.status = "Cancelled"
        appt.admin_override_note = f"Marked cancelled by admin: {reason}"
        appt.admin_override_at = now
        action_name = "appointment_cancelled"
        flash_msg = f"{appt.token_number} marked as Cancelled"
        flash_cat = "info"

    db.session.commit()
    log_activity(
        action_name,
        f"Token {appt.token_number} ({doc_name}, was {old_status}): {reason}",
    )
    flash(flash_msg, flash_cat)
    return redirect(url_for("admin_dashboard") + "#patients")


# Admin-only: Override discharge (mark Waiting/Called/In Consultation/Skipped -> Completed)
@app.route("/admin/appointments/<int:appointment_id>/discharge", methods=["POST"])
@role_required("admin")
def admin_discharge_appointment(appointment_id):
    return _apply_admin_appointment_override(appointment_id, "Completed")


# Admin-only: Override cancel (mark Waiting/Called/In Consultation/Skipped -> Cancelled)
@app.route("/admin/appointments/<int:appointment_id>/cancel", methods=["POST"])
@role_required("admin")
def admin_cancel_appointment(appointment_id):
    return _apply_admin_appointment_override(appointment_id, "Cancelled")


# Admin-only: Add a new doctor account and profile
@app.route("/admin/doctors/add", methods=["POST"])
@role_required("admin")
def admin_add_doctor():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()
    specialization_raw = request.form.get("specialization", "").strip()
    if specialization_raw == "__other__":
        specialization_raw = request.form.get("specialization_other", "").strip()
    specialization = normalize_department(specialization_raw)
    room_no = request.form.get("room_no", "").strip()
    prefix = request.form.get("prefix", "").strip()
    avg_minutes_raw = request.form.get("avg_consult_minutes", "").strip()
    max_patients_raw = request.form.get("max_patients_per_day", "").strip() or "30"

    if not name or not email or not password or not specialization or not room_no or not prefix or not avg_minutes_raw:
        flash("Please fill in all required doctor fields.", "danger")
        return redirect(url_for("admin_dashboard"))

    if not is_valid_email(email):
        flash("Please enter a valid email address for the doctor.", "danger")
        return redirect(url_for("admin_dashboard"))

    if len(password) < 6:
        flash("Doctor password must be at least 6 characters long.", "danger")
        return redirect(url_for("admin_dashboard"))

    # Prefix must be a single uppercase ASCII letter (A-Z)
    if len(prefix) != 1 or not prefix.isascii() or not prefix.isalpha() or not prefix.isupper():
        flash("Doctor prefix must be one uppercase letter (A-Z).", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        avg_consult_minutes = int(avg_minutes_raw)
        if avg_consult_minutes < 1 or avg_consult_minutes > 60:
            raise ValueError
    except ValueError:
        flash("Average consultation minutes must be between 1 and 60.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        max_patients_per_day = int(max_patients_raw)
        if max_patients_per_day < 1 or max_patients_per_day > 200:
            raise ValueError
    except ValueError:
        flash("Max patients per day must be between 1 and 200.", "danger")
        return redirect(url_for("admin_dashboard"))

    if User.query.filter_by(email=email).first():
        flash("A user with this email already exists.", "danger")
        return redirect(url_for("admin_dashboard"))

    if Doctor.query.filter_by(prefix=prefix).first():
        flash(f"Prefix '{prefix}' is already assigned to another doctor.", "danger")
        return redirect(url_for("admin_dashboard"))

    doc_user = User(
        name=name,
        email=email,
        phone=request.form.get("phone", "").strip() or "0000000000",
        role="doctor",
    )
    doc_user.set_password(password)
    db.session.add(doc_user)
    db.session.flush()

    doc_profile = Doctor(
        user_id=doc_user.id,
        specialization=specialization,
        room_no=room_no,
        avg_consult_minutes=avg_consult_minutes,
        prefix=prefix,
        is_active=True,
        max_patients_per_day=max_patients_per_day,
    )
    db.session.add(doc_profile)
    db.session.commit()
    log_activity("Add Doctor", f"Added {name} ({specialization}, prefix {prefix})")

    flash(f"Doctor {name} (prefix {prefix}) added successfully.", "success")
    return redirect(url_for("admin_dashboard") + "#tab-doctors")


# Admin-only: Edit a doctor's profile (name, phone, specialization, room_no, avg_consult_minutes, max_patients_per_day)
@app.route("/admin/doctors/<int:doctor_id>/edit", methods=["POST"])
@role_required("admin")
def admin_edit_doctor(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-doctors")

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    specialization_raw = request.form.get("specialization", "").strip()
    specialization = normalize_department(specialization_raw)
    room_no = request.form.get("room_no", "").strip()
    avg_minutes_raw = request.form.get("avg_consult_minutes", "").strip()
    max_patients_raw = request.form.get("max_patients_per_day", "").strip()

    if not name or not phone or not specialization or not room_no or not avg_minutes_raw or not max_patients_raw:
        flash("Please fill in all doctor fields.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-doctors")

    if not is_valid_phone(phone):
        flash("Phone number must be exactly 10 digits.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-doctors")

    try:
        avg_consult_minutes = int(avg_minutes_raw)
        if avg_consult_minutes < 1 or avg_consult_minutes > 60:
            raise ValueError
    except ValueError:
        flash("Average consultation minutes must be between 1 and 60.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-doctors")

    try:
        max_patients_per_day = int(max_patients_raw)
        if max_patients_per_day < 1 or max_patients_per_day > 200:
            raise ValueError
    except ValueError:
        flash("Max patients per day must be between 1 and 200.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-doctors")

    limit_changed = doctor.max_patients_per_day != max_patients_per_day
    doctor.user.name = name
    doctor.user.phone = phone
    doctor.specialization = specialization
    doctor.room_no = room_no
    doctor.avg_consult_minutes = avg_consult_minutes
    doctor.max_patients_per_day = max_patients_per_day
    db.session.commit()

    log_activity("Edit Doctor", f"Updated {name} ({specialization}, Room {room_no})")
    if limit_changed:
        log_activity("Change Daily Limit", f"{name} daily limit set to {max_patients_per_day}")

    flash(f"Updated {name}.", "success")
    return redirect(url_for("admin_dashboard") + "#tab-doctors")


# Admin-only: Deactivate a doctor (only if no active appointments today)
@app.route("/admin/doctors/<int:doctor_id>/deactivate", methods=["POST"])
@role_required("admin")
def admin_deactivate_doctor(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    has_active = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.date == date.today(),
        Appointment.status.in_(ACTIVE_QUEUE_STATUSES),
    ).first()
    if has_active:
        flash(
            f"Cannot deactivate {doctor.user.name}: active appointments exist for today.",
            "danger",
        )
        return redirect(url_for("admin_dashboard"))

    doctor.is_active = False
    db.session.commit()
    log_activity("Deactivate Doctor", f"Deactivated {doctor.user.name}")
    flash(f"{doctor.user.name} has been deactivated.", "info")
    return redirect(url_for("admin_dashboard"))


# Admin-only: Reactivate a doctor
@app.route("/admin/doctors/<int:doctor_id>/activate", methods=["POST"])
@role_required("admin")
def admin_activate_doctor(doctor_id):
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        flash("Doctor not found.", "danger")
        return redirect(url_for("admin_dashboard"))

    doctor.is_active = True
    db.session.commit()
    log_activity("Activate Doctor", f"Activated {doctor.user.name}")
    flash(f"{doctor.user.name} has been activated.", "success")
    return redirect(url_for("admin_dashboard"))


# Admin-only: Disable or enable a user account
@app.route("/admin/users/<int:user_id>/toggle-active", methods=["POST"])
@role_required("admin")
def admin_toggle_user_active(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if user.id == current_user.id:
        flash("You cannot disable your own account.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if user.role == "admin" and user.is_active:
        active_admins = User.query.filter_by(role="admin", is_active=True).count()
        if active_admins <= 1:
            flash("Cannot disable the last active admin.", "danger")
            return redirect(url_for("admin_dashboard") + "#tab-users")

    user.is_active = not user.is_active
    db.session.commit()
    action_label = "Enable User" if user.is_active else "Disable User"
    log_activity(action_label, f"{action_label} ({user.email})")
    flash(
        f"{user.name} has been {'enabled' if user.is_active else 'disabled'}.",
        "success" if user.is_active else "info",
    )
    return redirect(url_for("admin_dashboard") + "#tab-users")


# Admin-only: Generate random 8-char temporary password and show it once in a flash message
@app.route("/admin/users/<int:user_id>/reset-password", methods=["POST"])
@role_required("admin")
def admin_reset_user_password(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    alphabet = string.ascii_letters + string.digits
    temp_password = "".join(secrets.choice(alphabet) for _ in range(8))
    user.set_password(temp_password)
    db.session.commit()

    # Never store the temporary password in the activity log
    log_activity("Reset Password", f"Reset password for {user.email}")
    flash(f"Temporary password for {user.email}: {temp_password}", "warning")
    return redirect(url_for("admin_dashboard") + "#tab-users")


# Admin-only: Create a new receptionist account (same validation rules as register)
@app.route("/admin/users/add-receptionist", methods=["POST"])
@role_required("admin")
def admin_add_receptionist():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "").strip()

    if not name or not email or not phone or not password:
        flash("Please fill in all receptionist fields.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if not is_valid_email(email):
        flash("Please enter a valid email address.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if not is_valid_phone(phone):
        flash("Phone number must be exactly 10 digits.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if len(password) < 6:
        flash("Password must be at least 6 characters long.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    if User.query.filter_by(email=email).first():
        flash("An account with this email already exists.", "danger")
        return redirect(url_for("admin_dashboard") + "#tab-users")

    rec_user = User(
        name=name,
        email=email,
        phone=phone,
        role="receptionist",
        is_active=True,
    )
    rec_user.set_password(password)
    db.session.add(rec_user)
    db.session.commit()

    log_activity("Add Receptionist", f"Added receptionist {email}")
    flash(f"Receptionist {name} added successfully.", "success")
    return redirect(url_for("admin_dashboard") + "#tab-users")


# Prevent browser caching on authenticated pages so Back after logout shows no data
@app.after_request
def add_no_cache_headers(response):
    if current_user.is_authenticated:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


# Custom error handlers (never expose raw tracebacks)
@app.errorhandler(403)
def forbidden_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Access denied."}), 403
    return render_template("403.html"), 403


@app.errorhandler(404)
def not_found_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found."}), 404
    return render_template("404.html"), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error."}), 500
    return render_template("500.html"), 500


def get_local_ip():
    """Find the machine's LAN IP so phones on the same WiFi can connect."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


# Start the Flask development server when running this file directly
if __name__ == "__main__":
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        local_ip = get_local_ip()
        print("Smart Hospital Queue Management System running at:")
        print("  Local:   http://127.0.0.1:5000")
        print(f"  Network: http://{local_ip}:5000")
    app.run(host="0.0.0.0", port=5000, debug=True)
