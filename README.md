# 🏨 Hostel Management System

> Developed by **Bilawal Faiz**

A hostel resident management system built with Python. It ships in two flavours that share the same SQLite database:

- **Desktop app** (CustomTkinter): the main offline admin application.
- **Web app** (Flask): browser-based version of the same system.

Manage residents, rooms and beds, fees, complaints and backups, and generate printable **resident ID cards** with photo and QR code.

---

## ✨ Features

| Module | What it does |
| --- | --- |
| **Dashboard** | Live stats: residents, rooms, beds, fees and complaints at a glance |
| **Residents** | Add / edit / delete residents (Student, Employee, Labour), photo upload, search, PDF report export |
| **ID Cards** | Live card preview, download a single card as **PNG**, or download **all cards** in one go |
| **Excel Import** | Bulk-import residents from an Excel file, with a downloadable template |
| **Rooms & Beds** | Blocks, rooms and beds, assign / move / release residents, occupancy tracking |
| **Fees Management** | Fee records, payment status, Excel and PDF export |
| **Reports & Exports** | PDF / Excel reports |
| **Backup & Restore** | Manual and automatic backups, restore from any backup |
| **Complaints** | Track complaints by category, priority and status |

### 🪪 ID Card

Each resident gets a 1000×620 PNG card containing:

- Resident photo
- Name, Resident ID, Card ID, Type, Department, Status
- Room and bed number
- Issue and expiry date (valid for 1 year by default)
- QR code for verification

Card records are stored in a separate `resident_cards` table, so the existing `residents` data is never modified.

---

## 🛠 Tech Stack

- Python 3.10+
- CustomTkinter (desktop UI)
- Flask, Flask-SQLAlchemy (web)
- SQLite
- Pillow, qrcode (ID cards)
- pandas, openpyxl (Excel import/export)
- ReportLab (PDF reports)

---

## 🚀 Getting Started

### 1. Clone

```bash
git clone https://github.com/<your-username>/hostel_management.git
cd hostel_management
```

### 2. Run the Desktop App (recommended)

**Windows:** double-click `RUN_DESKTOP.bat` (installs the requirements and starts the app).

**Manual:**

```bash
pip install -r requirements_desktop.txt
python desktop_app.py
```

Default login:

| Username | Password |
| --- | --- |
| `admin` | `admin123` |

> ⚠️ Change the default password before using the app with real data.

### 3. Run the Web App (optional)

```bash
pip install -r requirements.txt
python app.py
```

Open <http://localhost:5000>. The ID card module is available at `/id-cards/`.

The database (`hostel_management.db`) is created automatically on first run.

---

## 📁 Project Structure

```
hostel_management/
├── desktop_app.py         # Desktop app (CustomTkinter)
├── desktop_id_cards.py    # ID card helpers for the desktop app
├── card_generator.py      # PNG ID card generator (Pillow + QR)
├── app.py                 # Flask app factory
├── routes.py              # Flask routes
├── id_card_routes.py      # Flask ID card blueprint
├── models.py              # SQLAlchemy models
├── config.py              # Configuration
├── templates/             # Flask templates
├── static/                # CSS
├── resident_photos/       # Uploaded resident photos (not committed)
├── requirements.txt       # Web dependencies
├── requirements_desktop.txt
└── RUN_DESKTOP.bat        # One-click launcher (Windows)
```

---

## 🔒 Privacy Note

The database and resident photos contain personal data. `.gitignore` already excludes `*.db` and image files. Before pushing to GitHub, make sure `hostel_management.db` and `resident_photos/` are **not** committed. If they were committed earlier, remove them from Git history.

---

## 📸 Screenshots

_Add screenshots here (dashboard, residents list, ID card preview)._

---

## 🗺 Roadmap

- [ ] Print option for ID cards
- [ ] PDF export for ID cards
- [ ] Role-based users (Admin / Warden)


---

## 👨‍💻 Developer

**Developed by Bilawal Faiz**

---

## 📄 License

Add a license of your choice (for example MIT) in a `LICENSE` file.
