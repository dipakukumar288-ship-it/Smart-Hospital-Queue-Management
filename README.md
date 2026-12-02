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

Once running, open your browser and visit `http://127.0.0.1:5000`.
