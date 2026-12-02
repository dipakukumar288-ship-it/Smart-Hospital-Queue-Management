# Smart Hospital Queue Management System (HS07)

A web-based hospital queue management system using digital tokens and live queue tracking to reduce patient waiting times.

## Tech Stack

- **Backend:** Python, Flask
- **Database:** SQLite via Flask-SQLAlchemy
- **Authentication:** Flask-Login
- **Frontend:** HTML, CSS, JavaScript, Bootstrap 5 (CDN), Font Awesome (CDN)

## Setup Instructions

### Windows

1. Open a terminal inside the `Smart-Hospital` folder.
2. Create a virtual environment:
   ```powershell
   python -m venv venv
   ```
3. Activate the virtual environment:
   ```powershell
   venv\Scripts\activate
   ```
4. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
5. Run the application:
   ```powershell
   python app.py
   ```

### Mac / Linux

1. Open a terminal inside the `Smart-Hospital` folder.
2. Create a virtual environment:
   ```bash
   python3 -m venv venv
   ```
3. Activate the virtual environment:
   ```bash
   source venv/bin/activate
   ```
4. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
5. Run the application:
   ```bash
   python app.py
   ```

Once running, open your browser and visit `http://127.0.0.1:5000` (or use the local WiFi URL printed in the terminal from a mobile device on the same network).

## Features

- **Patient:** Self-registration, doctor discovery with specialization filter, online appointment booking with automatic sequential token generation (`A001`, `A002`, ...), wait-time estimation, and live 5-second queue polling with turn alerts.
- **Doctor:** Role-protected dashboard showing today's queue, current patient details, and one-click workflow actions (`Call Next`, `Start Consultation`, `Complete`).
- **Receptionist:** Multi-doctor queue overview for today, walk-in patient registration (reusing existing patients by phone), and queue actions (`Call Next`, `Skip`, `Cancel`).
- **Admin:** Real-time summary KPI cards, interactive Chart.js analytics (`Patients per doctor`, `Hourly load`, `Status breakdown`), doctor onboarding and activate/deactivate controls, and user directory.

## Demo

See [DEMO.md](DEMO.md) for demo credentials, reset commands, and the 3-minute walkthrough script.

## Future Scope

- SMS alerts for upcoming turns and called tokens
- AI wait-time prediction based on historical consultation duration
- Multi-hospital support and branch management
- Dedicated mobile app for patients and staff
- Flask-SocketIO real-time updates replacing HTTP polling
