"""
Helper functions for Smart Hospital Queue Management System (HS07).
Phase 5+: Token generation, wait estimate, status transitions, and admin stats.
"""

from datetime import datetime, timedelta
from flask import has_request_context
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from models.database import ActivityLog, Appointment, ConsultRequest, Doctor, db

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
        "alerts": get_admin_alerts(target_date),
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


def log_activity(action, details=""):
    """Insert an ActivityLog row cleanly (safe when no user or request context exists)."""
    user_id = None
    role = "system"
    if has_request_context() and current_user and current_user.is_authenticated:
        user_id = current_user.id
        role = current_user.role

    entry = ActivityLog(
        user_id=user_id,
        role=role,
        action=action,
        details=details or "",
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def get_admin_alerts(target_date):
    """Compute live operational alert chips for Overview (no patient names)."""
    now = datetime.now()
    alerts = []

    # 1. Pending requests waiting > 15 minutes
    pending_reqs = ConsultRequest.query.filter_by(status="Pending").all()
    old_pending = sum(
        1
        for r in pending_reqs
        if r.created_at and (now - r.created_at).total_seconds() / 60.0 > 15
    )
    if old_pending > 0:
        alerts.append(
            {
                "level": "warning",
                "message": f"{old_pending} pending request(s) waiting over 15 min",
            }
        )

    all_doctors = Doctor.query.order_by(Doctor.prefix.asc()).all()
    active_doctors = [d for d in all_doctors if d.is_active]

    waiting_rows = (
        db.session.query(Appointment.doctor_id, db.func.count(Appointment.id))
        .filter(Appointment.date == target_date, Appointment.status == "Waiting")
        .group_by(Appointment.doctor_id)
        .all()
    )
    waiting_map = {doc_id: cnt for doc_id, cnt in waiting_rows}

    # 2. Active doctors with High load (9+ waiting), >20m break, or fully booked today
    for doc in active_doctors:
        w_cnt = waiting_map.get(doc.id, 0)
        if w_cnt >= 9:
            alerts.append(
                {
                    "level": "danger",
                    "message": f"High load: {doc.user.name} ({w_cnt} waiting)",
                }
            )
        if doc.is_paused and doc.paused_at and (now - doc.paused_at).total_seconds() / 60.0 > 20:
            alerts.append(
                {
                    "level": "warning",
                    "message": f"On break > 20 min: {doc.user.name}",
                }
            )
        left = doctor_slots_left(doc, target_date)
        if left is not None and left == 0:
            alerts.append(
                {
                    "level": "danger",
                    "message": f"Fully booked today: {doc.user.name}",
                }
            )

    # 3. Departments with no active doctor (existing Doctor departments or today's Pending requests)
    active_depts = {d.specialization for d in active_doctors}
    monitored_depts = {d.specialization for d in all_doctors} | {
        r.department
        for r in pending_reqs
        if r.department and r.department != "Any Department"
    }
    for dept in sorted(monitored_depts):
        if dept not in active_depts:
            alerts.append(
                {
                    "level": "warning",
                    "message": f"No active doctor in {dept}",
                }
            )

    return alerts


def report_date_range(range_key, target_date):
    """Normalize range_key ('today', '7d', '30d') and return (norm_key, start_date, end_date)."""
    if range_key == "7d":
        return "7d", target_date - timedelta(days=6), target_date
    if range_key == "30d":
        return "30d", target_date - timedelta(days=29), target_date
    return "today", target_date, target_date


def get_admin_report(range_key, target_date):
    """Build counts-only aggregate report metrics for today, 7d, or 30d (no patient names)."""
    norm_key, start_date, end_date = report_date_range(range_key, target_date)
    appts = (
        Appointment.query.filter(
            Appointment.date >= start_date,
            Appointment.date <= end_date,
        )
        .order_by(Appointment.date.asc(), Appointment.token_number.asc())
        .all()
    )

    completed = 0
    cancelled = 0
    skipped = 0
    wait_mins = []
    consult_mins = []
    hour_counts = {}
    dept_counts = {}
    doc_counts = {}
    day_counts = {}

    # Seed every day in the window so daily chart labels are contiguous
    cur_day = start_date
    while cur_day <= end_date:
        day_counts[cur_day.isoformat()] = 0
        cur_day += timedelta(days=1)

    for appt in appts:
        if appt.status == "Completed":
            completed += 1
        elif appt.status == "Cancelled":
            cancelled += 1
        elif appt.status == "Skipped":
            skipped += 1

        if appt.created_at is not None:
            hour_counts[appt.created_at.hour] = hour_counts.get(appt.created_at.hour, 0) + 1
            if appt.called_at is not None:
                wait_mins.append(max(0.0, (appt.called_at - appt.created_at).total_seconds() / 60.0))

        if appt.called_at is not None and appt.completed_at is not None and appt.completed_at >= appt.called_at:
            consult_mins.append((appt.completed_at - appt.called_at).total_seconds() / 60.0)

        dept_name = appt.department or (appt.doctor.specialization if appt.doctor else "General")
        dept_counts[dept_name] = dept_counts.get(dept_name, 0) + 1

        doc_name = appt.doctor.user.name if appt.doctor and appt.doctor.user else "Unknown"
        doc_counts[doc_name] = doc_counts.get(doc_name, 0) + 1

        day_key = appt.date.isoformat()
        day_counts[day_key] = day_counts.get(day_key, 0) + 1

    avg_wait = round(sum(wait_mins) / len(wait_mins), 1) if wait_mins else 0
    avg_consult = round(sum(consult_mins) / len(consult_mins), 1) if consult_mins else 0

    busiest_hour = None
    if hour_counts:
        peak_hr = max(hour_counts.items(), key=lambda item: (item[1], -item[0]))[0]
        busiest_hour = f"{peak_hr:02d}:00"

    return {
        "range": norm_key,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_visits": len(appts),
        "completed": completed,
        "cancelled": cancelled,
        "skipped": skipped,
        "avg_wait_minutes": avg_wait,
        "avg_consult_minutes": avg_consult,
        "busiest_hour": busiest_hour,
        "visits_per_department": [
            {"department": k, "count": v}
            for k, v in sorted(dept_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "visits_per_doctor": [
            {"doctor_name": k, "count": v}
            for k, v in sorted(doc_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "visits_per_day": [
            {"date": d_str, "count": cnt}
            for d_str, cnt in sorted(day_counts.items())
        ],
    }
