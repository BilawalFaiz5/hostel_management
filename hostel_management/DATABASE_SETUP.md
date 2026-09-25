# SQLite Database Setup

This project uses a real SQLite database file named `hostel_management.db` stored in the project root.

## First run

Activate the virtual environment and install dependencies:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

The application automatically creates the tables and sample data on first run.

## Database tables

- `residents`
- `hostel_blocks`
- `rooms`
- `beds`
- `room_assignments`
- `fees`
- `complaints`
- `check_in_outs`

The important relationship is `room_assignments.bed_id -> beds.id -> rooms.id -> hostel_blocks.id`. A resident is linked to a bed through `room_assignments.resident_id`.

## Reset database

Stop the server and delete `hostel_management.db`, then run `python app.py` again. The application will recreate the schema and sample data.
