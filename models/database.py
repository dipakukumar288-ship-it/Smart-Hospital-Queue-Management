"""
Database configuration and SQLAlchemy models for Smart Hospital (HS07).
Phase 1: User, Doctor, and Appointment models.
"""

from datetime import datetime
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

# Create the SQLAlchemy database instance (initialized in app.py)
db = SQLAlchemy()


class User(UserMixin, db.Model):
    """Represents any user account: patient, doctor, receptionist, or admin."""

    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    phone = db.Column(db.String(20), nullable=False, default="")
    # Allowed roles: "patient", "doctor", "receptionist", "admin"
    role = db.Column(db.String(20), nullable=False, default="patient")
    # Admins can disable/enable accounts; disabled accounts cannot log in
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def set_password(self, password):
        """Hash the plain-text password and store the hash."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verify a plain-text password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"


class Doctor(db.Model):
    """Stores extra profile details for users with role 'doctor'."""

    __tablename__ = "doctor"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    specialization = db.Column(db.String(100), nullable=False)
    room_no = db.Column(db.String(20), nullable=False)
    avg_consult_minutes = db.Column(db.Integer, nullable=False, default=10)
    # Single-letter prefix (e.g., "A") used to generate queue tokens in Phase 2
    prefix = db.Column(db.String(5), nullable=False)
    # Inactive doctors are hidden from booking without deleting historical records
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Doctors can pause their queue for a short break
    is_paused = db.Column(db.Boolean, nullable=False, default=False)
    paused_at = db.Column(db.DateTime, nullable=True)
    # Automatically call the next Waiting patient after completing a consultation
    auto_call_next = db.Column(db.Boolean, nullable=False, default=False)
    # Daily patient cap (None means unlimited)
    max_patients_per_day = db.Column(db.Integer, nullable=True, default=30)

    # Link back to User so doctor.user.name works easily
    user = db.relationship("User", backref=db.backref("doctor_profile", uselist=False))

    def __repr__(self):
        return f"<Doctor {self.prefix} - {self.specialization}>"


class Appointment(db.Model):
    """Stores patient appointments and queue status."""

    __tablename__ = "appointment"
    __table_args__ = (
        db.Index(
            "ix_appointment_doctor_date_token",
            "doctor_id",
            "date",
            "token_number",
            unique=True,
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctor.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    token_number = db.Column(db.String(20), nullable=False)
    # Allowed statuses:
    # Waiting, Called, In Consultation, Completed, Cancelled, Skipped
    status = db.Column(db.String(30), nullable=False, default="Waiting")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    called_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    department = db.Column(db.String(100), nullable=True)
    symptoms = db.Column(db.Text, nullable=True)
    time_limit_minutes = db.Column(db.Integer, nullable=True)
    doctor_notes = db.Column(db.Text, nullable=True)
    admin_override_note = db.Column(db.Text, nullable=True)
    admin_override_at = db.Column(db.DateTime, nullable=True)

    # Relationships to access appointment.patient and appointment.doctor directly
    patient = db.relationship("User", foreign_keys=[patient_id], backref="appointments")
    doctor = db.relationship("Doctor", foreign_keys=[doctor_id], backref="appointments")

    def __repr__(self):
        return f"<Appointment {self.token_number} ({self.status})>"


class ConsultRequest(db.Model):
    """Stores patient requests for a department doctor assignment."""

    __tablename__ = "consult_request"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    department = db.Column(db.String(100), nullable=False)
    symptoms = db.Column(db.Text, nullable=False)
    # Allowed statuses: "Pending", "Assigned", "Rejected"
    status = db.Column(db.String(20), nullable=False, default="Pending")
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), nullable=True)
    admin_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    # Relationships to patient and assigned appointment
    patient = db.relationship("User", foreign_keys=[patient_id], backref="consult_requests")
    appointment = db.relationship("Appointment", foreign_keys=[appointment_id], backref="consult_requests")

    def __repr__(self):
        return f"<ConsultRequest {self.department} ({self.status})>"


class ActivityLog(db.Model):
    """Audit trail recording administrative and queue configuration events."""

    __tablename__ = "activity_log"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    role = db.Column(db.String(20), nullable=False, default="system")
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    user = db.relationship("User", foreign_keys=[user_id], backref="activity_logs")

    def __repr__(self):
        return f"<ActivityLog {self.action} ({self.role})>"
