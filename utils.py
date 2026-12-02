"""
Helper functions for Smart Hospital Queue Management System (HS07).
Phase 5: Token generation, wait estimate, status transitions, and admin stats.
"""

from models.database import Appointment, Doctor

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


def get_admin_stats(target_date):
    """
    Compute queue and doctor statistics for a given date.

    Returns a dictionary with summary counts, average wait time (in minutes),
    per-doctor counts, hourly counts (0-23), and status breakdown.
    """
    appts = Appointment.query.filter_by(date=target_date).all()

    status_breakdown = {status: 0 for status in STATUS_BADGES}
    wait_durations = []
    doctor_counts = {}
    hour_counts = {hour: 0 for hour in range(24)}

    for appt in appts:
        status_breakdown[appt.status] = status_breakdown.get(appt.status, 0) + 1
        doctor_counts[appt.doctor_id] = doctor_counts.get(appt.doctor_id, 0) + 1

        if appt.created_at is not None:
            hour_counts[appt.created_at.hour] += 1

        if appt.called_at is not None and appt.created_at is not None:
            diff_minutes = (appt.called_at - appt.created_at).total_seconds() / 60.0
            wait_durations.append(max(0.0, diff_minutes))

    avg_wait_minutes = (
        round(sum(wait_durations) / len(wait_durations), 1)
        if wait_durations
        else 0
    )

    doctors = Doctor.query.order_by(Doctor.prefix.asc()).all()
    per_doctor = [
        {"name": doc.user.name, "count": doctor_counts.get(doc.id, 0)}
        for doc in doctors
    ]

    hourly = [{"hour": hour, "count": hour_counts[hour]} for hour in range(24)]

    return {
        "total_today": len(appts),
        "completed": status_breakdown["Completed"],
        "cancelled": status_breakdown["Cancelled"],
        "skipped": status_breakdown["Skipped"],
        "waiting": status_breakdown["Waiting"],
        "avg_wait_minutes": avg_wait_minutes,
        "per_doctor": per_doctor,
        "hourly": hourly,
        "status_breakdown": status_breakdown,
    }
