"""
Lightweight SQLite schema auto-migration and one-time department normalization
for Smart Hospital Queue Management System.
"""

from datetime import datetime
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from utils import normalize_department


def _format_sqlite_default(column):
    """Format a SQLite DEFAULT literal for NOT NULL columns with a default."""
    if column.default is None:
        return None
    if column.default.is_scalar:
        val = column.default.arg
        if isinstance(val, bool):
            return "1" if val else "0"
        if isinstance(val, (int, float)):
            return str(val)
        escaped = str(val).replace("'", "''")
        return f"'{escaped}'"
    if callable(column.default.arg):
        try:
            sample = column.default.arg()
        except TypeError:
            sample = column.default.arg(None)
        if isinstance(sample, datetime):
            return f"'{sample.strftime('%Y-%m-%d %H:%M:%S')}'"
    return None


def ensure_schema(db):
    """Add missing model columns via SQLite ALTER TABLE and normalize department names."""
    dialect = db.engine.dialect
    ddl_executed = False

    for table in db.metadata.sorted_tables:
        pragma_rows = db.session.execute(text(f'PRAGMA table_info("{table.name}")')).fetchall()
        if not pragma_rows:
            continue

        existing_cols = {row[1] for row in pragma_rows}
        for column in table.columns:
            if column.name in existing_cols:
                continue

            col_type = column.type.compile(dialect=dialect)
            if not column.nullable:
                default_sql = _format_sqlite_default(column)
                if default_sql is not None:
                    col_def = f"{col_type} NOT NULL DEFAULT {default_sql}"
                else:
                    col_def = col_type
            else:
                col_def = col_type

            alter_sql = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_def}'
            db.session.execute(text(alter_sql))
            print(f"[migrate] Added column {table.name}.{column.name} ({col_def})")
            ddl_executed = True

    if ddl_executed:
        db.session.commit()

    # Normalize existing department values once (only update rows that actually change)
    from models.database import Appointment, ConsultRequest, Doctor

    changed = False

    for doc in Doctor.query.all():
        norm = normalize_department(doc.specialization)
        if norm and doc.specialization != norm:
            doc.specialization = norm
            changed = True

    for appt in Appointment.query.filter(Appointment.department.isnot(None)).all():
        norm = normalize_department(appt.department)
        if appt.department and appt.department != norm:
            appt.department = norm
            changed = True

    for req in ConsultRequest.query.all():
        norm = normalize_department(req.department)
        if norm and req.department != norm:
            req.department = norm
            changed = True

    if changed:
        db.session.commit()

    # Ensure unique index on appointment (doctor_id, date, token_number)
    try:
        db.session.execute(
            text(
                'CREATE UNIQUE INDEX IF NOT EXISTS "ix_appointment_doctor_date_token" '
                'ON "appointment" ("doctor_id", "date", "token_number")'
            )
        )
        db.session.commit()
    except (IntegrityError, OperationalError) as exc:
        db.session.rollback()
        print(
            "[migrate] Warning: skipped unique index on appointment "
            f"(doctor_id, date, token_number): {exc}"
        )
