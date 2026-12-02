"""
Helper functions for Smart Hospital Queue Management System (HS07).
Phase 2: Token generation, estimated wait calculation, and status badges.
"""

from models.database import Appointment

# Bootstrap badge colors for each appointment status
STATUS_BADGES = {
    "Waiting": "warning",
    "Called": "primary",
    "In Consultation": "info",
    "Completed": "success",
    "Cancelled": "secondary",
    "Skipped": "danger",
}

# Statuses that represent patients still waiting or currently with the doctor
ACTIVE_QUEUE_STATUSES = ("Waiting", "Called", "In Consultation")

# Allowed server-side status transitions for appointments
ALLOWED_TRANSITIONS = {
    "Waiting": {"Called", "Skipped", "Cancelled"},
    "Called": {"In Consultation", "Skipped", "Cancelled"},
    "In Consultation": {"Completed"},
    "Skipped": {"Waiting"},
    "Completed": set(),
    "Cancelled": set(),
}


def can_change(old_status, new_status):
    """Return True if an appointment may transition from old_status to new_status."""
    return new_status in ALLOWED_TRANSITIONS.get(old_status, set())


def generate_token(doctor, appt_date):
    """
    Generate the next sequential queue token for a doctor on a specific date.

    Format: <doctor.prefix><3-digit number>, e.g., A001, A002, A003.
    We count ALL appointments for that doctor on that date (including Cancelled
    appointments) and add 1 so that token numbers are never reused on the same day.
    """
    total_for_day = Appointment.query.filter_by(
        doctor_id=doctor.id,
        date=appt_date,
    ).count()
    next_number = total_for_day + 1
    return f"{doctor.prefix}{next_number:03d}"


def estimate_wait(appointment):
    """
    Calculate how many active patients are ahead of this appointment and the
    estimated waiting time in minutes.

    Returns a tuple: (patients_ahead, estimated_minutes).
    """
    patients_ahead = Appointment.query.filter(
        Appointment.doctor_id == appointment.doctor_id,
        Appointment.date == appointment.date,
        Appointment.token_number < appointment.token_number,
        Appointment.status.in_(ACTIVE_QUEUE_STATUSES),
    ).count()

    estimated_minutes = patients_ahead * appointment.doctor.avg_consult_minutes
    return patients_ahead, estimated_minutes
