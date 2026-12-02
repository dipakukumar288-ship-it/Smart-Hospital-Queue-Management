"""
Helper functions for Smart Hospital Queue Management System (HS07).
Phase 5+: Token generation, wait estimate, status transitions, and admin stats.
"""

from datetime import datetime
from sqlalchemy.exc import IntegrityError

from models.database import Appointment, Doctor, db

# Bootstrap badge colors for each appointment status
STATUS_BADGES = {
    "Waiting": "warning",
    "Called": "primary",
    "In Consultation": "info",
    "Completed": "success",
    "Cancelled": "secondary",
    "Skipped": "danger",
}

# Standard hospital OPD departments (ordered for UI dropdowns)
STANDARD_DEPARTMENTS = [
    "General Medicine",
    "Cardiology",
    "Pediatrics",
    "Orthopedics",
    "Dermatology",
    "ENT",
    "Gynecology",
    "Neurology",
    "Ophthalmology",
    "Dentistry",
    "Psychiatry",
]


def normalize_department(text):
    """Strip whitespace, collapse repeated spaces, and title-case department names."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return ""
    titled = cleaned.title()
    if titled == "Ent":
        return "ENT"
    return titled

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


def doctor_booked_count(doctor, appt_date):
    """Return count of non-cancelled appointments for doctor on appt_date."""
    if not doctor:
        return 0
    return Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.date == appt_date,
        Appointment.status != "Cancelled",
    ).count()


def doctor_slots_left(doctor, appt_date):
    """Return remaining daily slots for doctor on appt_date, or None if unlimited."""
    if not doctor or doctor.max_patients_per_day is None:
        return None
    return max(0, doctor.max_patients_per_day - doctor_booked_count(doctor, appt_date))


def format_doctor_title(doctor):
    """Ensure doctor's display name starts with 'Dr. ' without duplicating it."""
    name = doctor.user.name.strip()
    return name if name.lower().startswith("dr.") else f"Dr. {name}"


def create_appointment(**fields):
    """
    Generate a token with generate_token(), insert Appointment, and commit.
    On IntegrityError (token collision), roll back and retry up to 3 times.
    """
    doctor = fields.pop("doctor", None)
    doctor_id = fields.get("doctor_id")
    appt_date = fields.get("date")
    if doctor is None and doctor_id is not None:
        doctor = db.session.get(Doctor, doctor_id)
    if doctor is None or appt_date is None:
        raise ValueError("create_appointment requires a doctor and date.")
    fields["doctor_id"] = doctor.id

    last_error = None
    for attempt in range(4):
        token = generate_token(doctor, appt_date)
        if attempt > 0:
            while Appointment.query.filter_by(
                doctor_id=doctor.id,
                date=appt_date,
                token_number=token,
            ).first():
                suffix = token[len(doctor.prefix):]
                num = int(suffix) + 1 if suffix.isdigit() else 1
                token = f"{doctor.prefix}{num:03d}"

        appt_data = dict(fields)
        appt_data["token_number"] = token
        appointment = Appointment(**appt_data)
        try:
            db.session.add(appointment)
            db.session.commit()
            return appointment
        except IntegrityError as exc:
            db.session.rollback()
            last_error = exc

    raise last_error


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


def get_live_doctors_stats(target_date):
    """
    Compute live queue counts and load levels for every active doctor on target_date.

    Returns a dictionary with 'summary' and 'doctors' (counts only, no patient names).
    """
    active_doctors = Doctor.query.filter(Doctor.is_active.is_(True)).order_by(Doctor.prefix.asc()).all()
    appts = (
        Appointment.query.filter_by(date=target_date)
        .order_by(Appointment.token_number.asc())
        .all()
    )

    appts_by_doc = {}
    for appt in appts:
        appts_by_doc.setdefault(appt.doctor_id, []).append(appt)

    now = datetime.now()
    doctor_cards = []
    total_waiting = 0
    doctors_on_break = 0
    busiest_name = "None"
    busiest_count = 0

    for doc in active_doctors:
        doc_appts = appts_by_doc.get(doc.id, [])
        waiting_list = [a for a in doc_appts if a.status == "Waiting"]
        waiting_count = len(waiting_list)
        seen_count = sum(1 for a in doc_appts if a.status == "Completed")
        skipped_count = sum(1 for a in doc_appts if a.status == "Skipped")
        cancelled_count = sum(1 for a in doc_appts if a.status == "Cancelled")
        total_doc = len(doc_appts)
        percent_done = round((seen_count / total_doc) * 100) if total_doc > 0 else 0

        serving_appt = next(
            (a for a in doc_appts if a.status in ("In Consultation", "Called")),
            None,
        )
        now_serving = serving_appt.token_number if serving_appt else None

        longest_wait_minutes = 0
        if waiting_list:
            oldest_created = min(a.created_at for a in waiting_list if a.created_at is not None)
            longest_wait_minutes = max(0, round((now - oldest_created).total_seconds() / 60))

        if waiting_count <= 3:
            load_level = "Low"
        elif waiting_count <= 8:
            load_level = "Medium"
        else:
            load_level = "High"

        total_waiting += waiting_count
        if doc.is_paused:
            doctors_on_break += 1
        if waiting_count > busiest_count:
            busiest_count = waiting_count
            busiest_name = doc.user.name

        doctor_cards.append(
            {
                "doctor_id": doc.id,
                "doctor_name": doc.user.name,
                "department": doc.specialization,
                "room_no": doc.room_no,
                "is_paused": doc.is_paused,
                "now_serving": now_serving,
                "waiting_count": waiting_count,
                "seen_count": seen_count,
                "skipped_count": skipped_count,
                "cancelled_count": cancelled_count,
                "percent_done": percent_done,
                "longest_wait_minutes": longest_wait_minutes,
                "load_level": load_level,
            }
        )

    return {
        "summary": {
            "total_waiting": total_waiting,
            "busiest_doctor": busiest_name,
            "doctors_on_break": doctors_on_break,
        },
        "doctors": doctor_cards,
    }
