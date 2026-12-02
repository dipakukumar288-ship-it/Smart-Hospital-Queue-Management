# Smart Hospital Queue Management System (HS07) — Demo Guide

## Reset Before Every Demo

Run these commands inside the `Smart-Hospital` folder (with `venv` activated) before starting a demo:

```bash
python seed.py
python app.py
```

`seed.py` resets the database with 12 accounts, 5 doctors, historical data for charts, and 3 `Waiting` appointments today per doctor (`A001`–`A003` for Dr. Amit Sharma).  
`demo@example.com` is intentionally **not** seeded so you can register it live during the demo.

---

## Demo Login Accounts

| Role | Email | Password |
|---|---|---|
| **Patient** | `rahul@example.com` | `patient123` |
| **Doctor** | `amit@hospital.com` | `doctor123` |
| **Receptionist** | `reception@hospital.com` | `reception123` |
| **Admin** | `admin@hospital.com` | `admin123` |

---

## 3-Minute Step-by-Step Demo Script

### 1. Live Registration & Token Booking (~45 seconds)
1. Open the home page (`http://127.0.0.1:5000`) and click **Register**.
2. Register a new patient using **`demo@example.com`** (any 10-digit phone, e.g. `9876543210`, password `demo123`), then log in.
3. Click **Find Doctors**, filter by **Cardiology** (or select **Dr. Amit Sharma**), and book an appointment for **today**.
4. Highlight the generated token **`A004`** on the confirmation page.

### 2. Live Queue Tracking (~30 seconds)
1. Point out the **Patients Ahead** (`3`) and **Estimated Wait** (`30 minutes`) on the confirmation page.
2. Click **Live Queue** to show the `Now Serving` banner (`No one yet`), `My Position` (`#4`), and the `A004` row highlighted with **`You`**.
3. Keep this tab (or the `/appointment/<id>` confirmation tab) open.

### 3. Doctor Calls Next Patient (~45 seconds)
1. In an incognito/second browser window, log in as **Dr. Amit Sharma** (`amit@hospital.com` / `doctor123`).
2. Show the **Current Patient** card (`No active patient`) and today's queue (`A001`–`A004`).
3. Click **Call Next** (`A001` becomes `Called`).
4. Note how **Start Consultation** and **Complete** progress the active patient, and show how the patient's `/appointment/<id>` confirmation page polls every 5 seconds and displays **`Your turn! Please go to Room 101.`** as soon as their token is called.

### 4. Receptionist Walk-In & Queue Control (~30 seconds)
1. Log in as **Receptionist** (`reception@hospital.com` / `reception123`).
2. At the top walk-in form, add a walk-in patient for **Dr. Amit Sharma** to receive token **`A005`**.
3. Point out today's queues grouped by all 5 doctors with **Call Next**, **Skip**, and **Cancel** actions.

### 5. Admin Analytics & Doctor Management (~30 seconds)
1. Log in as **Admin** (`admin@hospital.com` / `admin123`).
2. Show the 4 live KPI cards (**Total Today**, **Completed**, **Waiting**, **Average Wait**) and the Chart.js graphs (**Patients per doctor**, **Hourly load**, **Status breakdown**).
3. Scroll to the **Doctors** table (Activate/Deactivate + Add Doctor form) and the read-only **Users** table.
