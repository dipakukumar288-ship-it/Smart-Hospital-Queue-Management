"""
Seed script for Smart Hospital Queue Management System (HS07).
Drops and recreates all database tables, then inserts sample accounts
(1 admin, 1 receptionist, 5 doctors, 5 patients), Completed appointments
for the previous 5 days, and 3 Waiting appointments for today per doctor.
"""

from datetime import date, datetime, time, timedelta
import random

from app import app
from models.database import Appointment, Doctor, User, db
from utils import generate_token


def seed_database():
    """Reset database and populate initial test users, doctors, and appointments."""
    with app.app_context():
        # Drop existing tables and recreate them from the models
        db.drop_all()
        db.create_all()

        created_accounts = []

        # 1. Create Admin account
        admin = User(
            name="Hospital Admin",
            email="admin@hospital.com",
            phone="9000000001",
            role="admin",
        )
        admin.set_password("admin123")
        db.session.add(admin)
        created_accounts.append(("admin", admin.name, admin.email, "admin123"))

        # 2. Create Receptionist account
        receptionist = User(
            name="Reception Desk",
            email="reception@hospital.com",
            phone="9000000002",
            role="receptionist",
        )
        receptionist.set_password("reception123")
        db.session.add(receptionist)
        created_accounts.append(("receptionist", receptionist.name, receptionist.email, "reception123"))

        # 3. Create 5 Doctor accounts and their Doctor profile records
        doctors_data = [
            ("Dr. Amit Sharma", "amit@hospital.com", "Cardiology", "101", "A", "9000000101"),
            ("Dr. Neha Verma", "neha@hospital.com", "Pediatrics", "102", "B", "9000000102"),
            ("Dr. Rajesh Singh", "rajesh@hospital.com", "Orthopedics", "103", "C", "9000000103"),
            ("Dr. Priya Mehta", "priya.mehta@hospital.com", "Dermatology", "104", "D", "9000000104"),
            ("Dr. Sanjay Kumar", "sanjay@hospital.com", "General Medicine", "105", "E", "9000000105"),
        ]

        doctor_profiles = []
        for name, email, specialization, room_no, prefix, phone in doctors_data:
            doc_user = User(
                name=name,
                email=email,
                phone=phone,
                role="doctor",
            )
            doc_user.set_password("doctor123")
            db.session.add(doc_user)
            # Flush so doc_user gets an ID before creating the Doctor record
            db.session.flush()

            doc_profile = Doctor(
                user_id=doc_user.id,
                specialization=specialization,
                room_no=room_no,
                avg_consult_minutes=10,
                prefix=prefix,
                is_active=True,
            )
            db.session.add(doc_profile)
            db.session.flush()
            doctor_profiles.append(doc_profile)
            created_accounts.append(("doctor", f"{name} ({specialization}, Room {room_no}, Prefix {prefix})", email, "doctor123"))

        # 4. Create 5 Patient accounts
        patients_data = [
            ("Rahul", "rahul@example.com", "9800000001"),
            ("Aman", "aman@example.com", "9800000002"),
            ("Priya", "priya@example.com", "9800000003"),
            ("Sneha", "sneha@example.com", "9800000004"),
            ("Vikram", "vikram@example.com", "9800000005"),
        ]

        patient_users = []
        for name, email, phone in patients_data:
            patient = User(
                name=name,
                email=email,
                phone=phone,
                role="patient",
            )
            patient.set_password("patient123")
            db.session.add(patient)
            db.session.flush()
            patient_users.append(patient)
            created_accounts.append(("patient", name, email, "patient123"))

        today = date.today()

        # 5. Create Completed appointments for the previous 5 days (8-12 per day)
        historical_appointments = 0
        for days_ago in range(1, 6):
            past_date = today - timedelta(days=days_ago)
            daily_count = random.randint(8, 12)
            for _ in range(daily_count):
                doc_profile = random.choice(doctor_profiles)
                patient_user = random.choice(patient_users)
                hour = random.randint(9, 17)
                minute = random.randint(0, 59)
                created_at = datetime.combine(past_date, time(hour, minute))
                called_at = created_at + timedelta(minutes=random.randint(4, 20))
                completed_at = called_at + timedelta(minutes=random.randint(5, 15))

                token = generate_token(doc_profile, past_date)
                past_appt = Appointment(
                    patient_id=patient_user.id,
                    doctor_id=doc_profile.id,
                    date=past_date,
                    token_number=token,
                    status="Completed",
                    created_at=created_at,
                    called_at=called_at,
                    completed_at=completed_at,
                )
                db.session.add(past_appt)
                db.session.flush()
                historical_appointments += 1

        # 6. Create 3 Waiting appointments for today per doctor (using sample patients)
        today_appointments = 0
        for doc_idx, doc_profile in enumerate(doctor_profiles):
            for offset in range(3):
                patient_user = patient_users[(doc_idx + offset) % len(patient_users)]
                token = generate_token(doc_profile, today)
                appt = Appointment(
                    patient_id=patient_user.id,
                    doctor_id=doc_profile.id,
                    date=today,
                    token_number=token,
                    status="Waiting",
                )
                db.session.add(appt)
                # Flush after each insert so generate_token counts the newly added appointment
                db.session.flush()
                today_appointments += 1

        # Save all changes to SQLite
        db.session.commit()

        # Print summary of created accounts and appointments
        print("=== Database Seeded Successfully ===")
        print(f"Total accounts created: {len(created_accounts)}")
        print(f"Historical completed appointments (past 5 days): {historical_appointments}")
        print(f"Today's waiting appointments: {today_appointments} (3 per doctor)")
        print("-" * 70)
        for role, label, email, password in created_accounts:
            print(f"[{role.upper():12}] {label} | Email: {email} | Password: {password}")
        print("-" * 70)


if __name__ == "__main__":
    seed_database()
