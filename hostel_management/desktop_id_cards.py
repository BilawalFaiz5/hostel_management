"""ID card helpers for the desktop app (sqlite3 based, no Flask needed)."""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

from card_generator import HostelCardGenerator

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VALIDITY_DAYS = 365
_FMT = '%Y-%m-%d %H:%M:%S'


def ensure_card_table(conn):
    # Same layout as the Flask ResidentCard model, so both apps can share it.
    conn.execute('''
        CREATE TABLE IF NOT EXISTS resident_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL UNIQUE,
            issue_date DATETIME NOT NULL,
            expiry_date DATETIME NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'Active',
            qr_data TEXT,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL,
            FOREIGN KEY(resident_id) REFERENCES residents(id) ON DELETE CASCADE
        )
    ''')
    conn.commit()


def _qr_text(r):
    return (f"HOSTEL-ID-CARD|Card ID:{r['card_id']}|"
            f"Resident ID:{r['resident_id']}|Name:{r['name']}")


def _parse(value):
    if isinstance(value, datetime):
        return value
    for fmt in (_FMT, '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(value), fmt)
        except (ValueError, TypeError):
            continue
    return None


def get_or_create_card(conn, r):
    """r = residents row (needs id, card_id, resident_id, name)."""
    now = datetime.now()
    row = conn.execute('SELECT * FROM resident_cards WHERE resident_id=?', (r['id'],)).fetchone()
    qr = _qr_text(r)
    if row is None:
        conn.execute(
            'INSERT INTO resident_cards (resident_id, issue_date, expiry_date, status, qr_data, created_at, updated_at) '
            'VALUES (?,?,?,?,?,?,?)',
            (r['id'], now.strftime(_FMT), (now + timedelta(days=VALIDITY_DAYS)).strftime(_FMT),
             'Active', qr, now.strftime(_FMT), now.strftime(_FMT)))
        conn.commit()
        row = conn.execute('SELECT * FROM resident_cards WHERE resident_id=?', (r['id'],)).fetchone()
    elif row['qr_data'] != qr:
        conn.execute('UPDATE resident_cards SET qr_data=?, updated_at=? WHERE id=?',
                     (qr, now.strftime(_FMT), row['id']))
        conn.commit()
        row = conn.execute('SELECT * FROM resident_cards WHERE id=?', (row['id'],)).fetchone()
    return row


def _photo(r):
    raw = (r['photo_path'] if 'photo_path' in r.keys() else None) or \
          (r['profile_photo'] if 'profile_photo' in r.keys() else None)
    if not raw:
        return None
    raw = str(raw)
    if os.path.isfile(raw):
        return raw
    # DB may hold a path from another PC: fall back to local resident_photos folder
    local = os.path.join(BASE_DIR, 'resident_photos', os.path.basename(raw.replace('\\', '/')))
    return local if os.path.isfile(local) else None


def render_card(conn, resident_row, assignment_row=None):
    """Return PIL image of the card."""
    card = get_or_create_card(conn, resident_row)
    resident = SimpleNamespace(
        name=resident_row['name'], resident_id=resident_row['resident_id'],
        card_id=resident_row['card_id'], resident_type=resident_row['resident_type'],
        department=resident_row['department'], status=resident_row['status'],
        profile_photo=_photo(resident_row))
    assignment = None
    if assignment_row:
        room = SimpleNamespace(room_number=f"{assignment_row['block_code']}-{assignment_row['room_number']}")
        assignment = SimpleNamespace(bed=SimpleNamespace(room=room, bed_number=assignment_row['bed_number']))
    card_obj = SimpleNamespace(issue_date=_parse(card['issue_date']),
                               expiry_date=_parse(card['expiry_date']), qr_data=card['qr_data'])
    return HostelCardGenerator().generate_card(resident, card_obj, assignment)
