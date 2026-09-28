import os
import re
import sqlite3
import hashlib
import uuid
import shutil
import zipfile
import urllib.request
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

import customtkinter as ctk
import pandas as pd
from reportlab.lib import colors as pdf_colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from tkcalendar import DateEntry
from desktop_id_cards import ensure_card_table, render_card

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'hostel_management.db')

ctk.set_appearance_mode('dark')
ctk.set_default_color_theme('blue')

COLORS = {
    'bg': '#07111F',
    'sidebar': '#0A172A',
    'panel': '#0E1D31',
    'panel2': '#12253D',
    'border': '#1D3655',
    'text': '#F4F7FB',
    'muted': '#91A4BA',
    'blue': '#3977FF',
    'green': '#18C79A',
    'orange': '#F59E0B',
    'purple': '#9B5CFF',
    'red': '#FF5B67',
    'cyan': '#21C7E8',
}


def normalize_key(value):
    value = str(value or '').strip().lower()
    value = re.sub(r'[^a-z0-9]+', ' ', value)
    return re.sub(r'\s+', ' ', value).strip()


ALIASES = {
    'name': ['name', 'full name', 'student name', 'resident name', 'employee name', 'student/employee name'],
    'phone': ['phone', 'phone number', 'mobile', 'mobile number', 'contact', 'contact number'],
    'email': ['email', 'email address'],
    'cnic': ['cnic', 'cnic number', 'national id', 'national id number'],
    'resident_type': ['resident type', 'type', 'category', 'student employee', 'student/employee', 'role'],
    'department': ['department', 'program', 'program/department', 'course', 'faculty', 'class'],
    'joining_date': ['joining date', 'join date', 'admission date', 'date of joining', 'timestamp'],
    'emergency_contact_name': ['emergency name', 'emergency contact', 'guardian name', 'parent name', 'father name'],
    'emergency_contact_phone': ['emergency phone', 'emergency contact phone', 'guardian phone', 'parent phone'],
    'status': ['status'],
    'block_code': ['block', 'block code', 'hostel block'],
    'room_number': ['room', 'room no', 'room number', 'room no.'],
    'bed_number': ['bed', 'bed no', 'bed number', 'bed no.'],
    'photo': ['photo', 'photo path', 'image', 'image path', 'picture', 'picture path', 'profile photo'],
}


def detect_columns(columns):
    normalized = {normalize_key(c): c for c in columns}
    result = {}
    for target, aliases in ALIASES.items():
        for alias in aliases:
            key = normalize_key(alias)
            if key in normalized:
                result[target] = normalized[key]
                break
    return result


class DB:
    def __init__(self, path):
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.ensure_management_schema()

    def ensure_management_schema(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS app_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'Admin',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS hostel_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                block_name TEXT NOT NULL,
                block_code TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                block_id INTEGER NOT NULL,
                room_number TEXT NOT NULL,
                floor TEXT,
                room_type TEXT DEFAULT 'Standard',
                total_beds INTEGER NOT NULL DEFAULT 1,
                occupied_beds INTEGER NOT NULL DEFAULT 0,
                UNIQUE(block_id, room_number),
                FOREIGN KEY(block_id) REFERENCES hostel_blocks(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS beds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                bed_number TEXT NOT NULL,
                is_occupied INTEGER NOT NULL DEFAULT 0,
                UNIQUE(room_id, bed_number),
                FOREIGN KEY(room_id) REFERENCES rooms(id) ON DELETE CASCADE
            );
        ''')
        cols = {r['name'] for r in self.conn.execute('PRAGMA table_info(fees)').fetchall()}
        for name, ddl in [('due_date','TEXT'),('payment_date','TEXT'),('paid_amount','REAL DEFAULT 0'),('notes','TEXT')]:
            if cols and name not in cols:
                self.conn.execute(f'ALTER TABLE fees ADD COLUMN {name} {ddl}')
        resident_cols = {r['name'] for r in self.conn.execute('PRAGMA table_info(residents)').fetchall()}
        if resident_cols and 'photo_path' not in resident_cols:
            self.conn.execute('ALTER TABLE residents ADD COLUMN photo_path TEXT')
        self.conn.execute(
            'INSERT OR IGNORE INTO app_users (username, password_hash, role, created_at) VALUES (?,?,?,?)',
            ('admin', hashlib.sha256('admin123'.encode('utf-8')).hexdigest(), 'Admin', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        )
        ensure_card_table(self.conn)
        self.conn.commit()

    def verify_admin(self, username, password):
        row = self.conn.execute(
            'SELECT id, username, role FROM app_users WHERE username=? AND password_hash=? AND role=?',
            (username.strip(), hashlib.sha256(password.encode('utf-8')).hexdigest(), 'Admin')
        ).fetchone()
        return row is not None

    def list_blocks(self):
        return self.query('SELECT * FROM hostel_blocks ORDER BY block_code')

    def add_block(self, name, code):
        self.conn.execute('INSERT INTO hostel_blocks (block_name, block_code) VALUES (?,?)', (name.strip(), code.strip().upper()))
        self.conn.commit()

    def delete_block(self, block_id):
        rooms = self.scalar('SELECT COUNT(*) FROM rooms WHERE block_id=?', (block_id,))
        if rooms:
            return False, 'This block has rooms. Delete/move its rooms first.'
        self.conn.execute('DELETE FROM hostel_blocks WHERE id=?', (block_id,))
        self.conn.commit()
        return True, 'Block deleted'

    def add_room(self, block_id, room_number, floor, room_type, total_beds):
        cur = self.conn.execute('''INSERT INTO rooms
            (block_id, room_number, floor, room_type, total_beds, occupied_beds)
            VALUES (?,?,?,?,?,0)''', (block_id, room_number.strip(), floor.strip(), room_type, total_beds))
        room_id = cur.lastrowid
        for n in range(1, total_beds + 1):
            self.conn.execute('INSERT INTO beds (room_id, bed_number, is_occupied) VALUES (?,?,0)', (room_id, str(n)))
        self.conn.commit()
        return room_id

    def update_room(self, room_id, block_id, room_number, floor, room_type, total_beds):
        room = self.conn.execute('SELECT * FROM rooms WHERE id=?', (room_id,)).fetchone()
        if not room:
            raise ValueError('Room not found.')
        occupied = self.scalar('SELECT COUNT(*) FROM beds WHERE room_id=? AND is_occupied=1', (room_id,))
        if total_beds < occupied:
            raise ValueError(f'Cannot reduce beds below occupied beds ({occupied}).')
        self.conn.execute('UPDATE rooms SET block_id=?, room_number=?, floor=?, room_type=?, total_beds=? WHERE id=?',
                          (block_id, room_number.strip(), floor.strip(), room_type, total_beds, room_id))
        current = self.scalar('SELECT COUNT(*) FROM beds WHERE room_id=?', (room_id,))
        if total_beds > current:
            for n in range(current + 1, total_beds + 1):
                self.conn.execute('INSERT INTO beds (room_id, bed_number, is_occupied) VALUES (?,?,0)', (room_id, str(n)))
        elif total_beds < current:
            removable = self.query('SELECT id FROM beds WHERE room_id=? AND is_occupied=0 ORDER BY CAST(bed_number AS INTEGER) DESC, id DESC LIMIT ?', (room_id, current-total_beds))
            if len(removable) != current-total_beds:
                raise ValueError('Not enough empty beds available to reduce the room capacity.')
            for b in removable:
                self.conn.execute('DELETE FROM beds WHERE id=?', (b['id'],))
        self.refresh_room_occupancy(room_id)
        self.conn.commit()

    def delete_room(self, room_id):
        occupied = self.scalar('SELECT COUNT(*) FROM beds WHERE room_id=? AND is_occupied=1', (room_id,))
        if occupied:
            return False, 'This room has occupied beds and cannot be deleted.'
        self.conn.execute('DELETE FROM rooms WHERE id=?', (room_id,))
        self.conn.commit()
        return True, 'Room deleted'

    def add_fee(self, resident_id, fee_type, amount, due_date, payment_status, paid_amount, payment_date, billing_month, notes):
        self.conn.execute('''INSERT INTO fees
            (resident_id, fee_type, amount, due_date, payment_status, paid_amount, payment_date, billing_month, notes)
            VALUES (?,?,?,?,?,?,?,?,?)''',
            (resident_id, fee_type, amount, due_date or None, payment_status,
             paid_amount, payment_date or None, billing_month or None, notes or None))
        self.conn.commit()

    def close(self):
        self.conn.close()

    def scalar(self, sql, params=()):
        row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else 0

    def query(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def execute(self, sql, params=()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def dashboard(self):
        total = self.scalar('SELECT COUNT(*) FROM residents')
        students = self.scalar("SELECT COUNT(*) FROM residents WHERE resident_type='Student' AND status='Active'")
        employees = self.scalar("SELECT COUNT(*) FROM residents WHERE resident_type='Employee' AND status='Active'")
        workers = self.scalar("SELECT COUNT(*) FROM residents WHERE resident_type='Labour' AND status='Active'")
        rooms = self.scalar('SELECT COUNT(*) FROM rooms')
        beds = self.scalar('SELECT COUNT(*) FROM beds')
        occupied = self.scalar('SELECT COUNT(*) FROM beds WHERE is_occupied=1')
        available = beds - occupied
        unpaid = self.scalar("SELECT COALESCE(SUM(amount),0) FROM fees WHERE payment_status='Unpaid'")
        complaints = self.scalar("SELECT COUNT(*) FROM complaints WHERE status IN ('Pending','In Progress')")
        return locals()

    def next_resident_id(self, resident_type):
        prefix = {'Student': 'ST', 'Employee': 'EM', 'Labour': 'LB'}.get(resident_type, 'RE')
        year = datetime.now().year
        rows = self.query("SELECT resident_id FROM residents WHERE resident_id LIKE ?", (f'HR-{year}-{prefix}%',))
        nums = []
        for r in rows:
            m = re.search(r'(\d+)$', r['resident_id'] or '')
            if m:
                nums.append(int(m.group(1)))
        return f'HR-{year}-{prefix}{(max(nums, default=0)+1):05d}'

    def add_resident(self, data):
        resident_type = data['resident_type']
        resident_id = self.next_resident_id(resident_type)
        card_id = str(uuid.uuid4()).replace('-', '')[:12].upper()
        cur = self.conn.execute('''
            INSERT INTO residents
            (resident_id, card_id, name, email, phone, cnic, resident_type, department,
             joining_date, emergency_contact_name, emergency_contact_phone, status, photo_path)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            resident_id, card_id, data['name'], data.get('email'), data['phone'], data.get('cnic'),
            resident_type, data.get('department'), data.get('joining_date') or datetime.now().isoformat(),
            data.get('emergency_contact_name'), data.get('emergency_contact_phone'), data.get('status', 'Active'), data.get('photo_path')
        ))
        self.conn.commit()
        return cur.lastrowid, resident_id

    def find_bed(self, room_number, bed_number, block_code=''):
        params = [room_number]
        sql = 'SELECT r.*, b.block_code FROM rooms r JOIN hostel_blocks b ON b.id=r.block_id WHERE r.room_number=?'
        if block_code:
            sql += ' AND b.block_code=?'
            params.append(block_code)
        room = self.conn.execute(sql, params).fetchone()
        if not room:
            return None, None, 'Room not found'
        bed = self.conn.execute('SELECT * FROM beds WHERE room_id=? AND bed_number=?', (room['id'], bed_number)).fetchone()
        if not bed:
            return room, None, 'Bed not found'
        return room, bed, None

    def assign(self, resident_id, room_number, bed_number, block_code=''):
        room, bed, err = self.find_bed(room_number, bed_number, block_code)
        if err:
            return False, err
        if bed['is_occupied']:
            return False, 'Bed is already occupied'
        existing = self.conn.execute("SELECT id FROM room_assignments WHERE resident_id=? AND status='Active'", (resident_id,)).fetchone()
        if existing:
            return False, 'Resident already has an active room assignment'
        self.conn.execute('INSERT INTO room_assignments (resident_id, bed_id, assignment_date, status) VALUES (?,?,?,?)',
                           (resident_id, bed['id'], datetime.now().isoformat(), 'Active'))
        self.conn.execute('UPDATE beds SET is_occupied=1 WHERE id=?', (bed['id'],))
        self.refresh_room_occupancy(room['id'])
        self.conn.commit()
        return True, 'Assigned'

    def refresh_room_occupancy(self, room_id):
        self.conn.execute('UPDATE rooms SET occupied_beds=(SELECT COUNT(*) FROM beds WHERE room_id=? AND is_occupied=1) WHERE id=?', (room_id, room_id))

    def resident_assignment(self, resident_id):
        return self.conn.execute('''
            SELECT ra.id AS assignment_id, ra.bed_id, ra.status, r.room_number, b.bed_number, hb.block_code, hb.block_name
            FROM room_assignments ra
            JOIN beds b ON b.id=ra.bed_id
            JOIN rooms r ON r.id=b.room_id
            JOIN hostel_blocks hb ON hb.id=r.block_id
            WHERE ra.resident_id=? AND ra.status='Active'
            LIMIT 1
        ''', (resident_id,)).fetchone()

    def remove_assignment(self, resident_id):
        row = self.conn.execute('''
            SELECT ra.id, ra.bed_id, b.room_id
            FROM room_assignments ra JOIN beds b ON b.id=ra.bed_id
            WHERE ra.resident_id=? AND ra.status='Active'
            LIMIT 1
        ''', (resident_id,)).fetchone()
        if not row:
            return
        self.conn.execute('DELETE FROM room_assignments WHERE id=?', (row['id'],))
        self.conn.execute('UPDATE beds SET is_occupied=0 WHERE id=?', (row['bed_id'],))
        self.refresh_room_occupancy(row['room_id'])

    def move_assignment(self, resident_id, room_number, bed_number, block_code=''):
        room, bed, err = self.find_bed(room_number, bed_number, block_code)
        if err:
            return False, err
        current = self.resident_assignment(resident_id)
        if current and str(current['bed_id']) == str(bed['id']):
            return True, 'Assignment unchanged'
        if bed['is_occupied']:
            return False, 'Bed is already occupied'
        old_room_id = None
        if current:
            old = self.conn.execute('SELECT bed_id FROM room_assignments WHERE id=?', (current['assignment_id'],)).fetchone()
            if old:
                old_room = self.conn.execute('SELECT room_id FROM beds WHERE id=?', (old['bed_id'],)).fetchone()
                old_room_id = old_room['room_id'] if old_room else None
                self.conn.execute('DELETE FROM room_assignments WHERE id=?', (current['assignment_id'],))
                self.conn.execute('UPDATE beds SET is_occupied=0 WHERE id=?', (old['bed_id'],))
        self.conn.execute('INSERT INTO room_assignments (resident_id, bed_id, assignment_date, status) VALUES (?,?,?,?)',
                           (resident_id, bed['id'], datetime.now().isoformat(), 'Active'))
        self.conn.execute('UPDATE beds SET is_occupied=1 WHERE id=?', (bed['id'],))
        if old_room_id:
            self.refresh_room_occupancy(old_room_id)
        self.refresh_room_occupancy(room['id'])
        self.conn.commit()
        return True, 'Assignment updated'

    def update_resident(self, resident_id, data):
        self.conn.execute('''
            UPDATE residents SET name=?, email=?, phone=?, cnic=?, resident_type=?, department=?,
                joining_date=?, emergency_contact_name=?, emergency_contact_phone=?, status=?, photo_path=?, updated_at=?
            WHERE id=?
        ''', (
            data['name'], data.get('email') or None, data['phone'], data.get('cnic') or None,
            data['resident_type'], data.get('department') or None, data.get('joining_date') or datetime.now().isoformat(),
            data.get('emergency_contact_name') or None, data.get('emergency_contact_phone') or None,
            data.get('status', 'Active'), data.get('photo_path'), datetime.now().isoformat(), resident_id
        ))
        self.conn.commit()

    def delete_resident(self, resident_id):
        self.remove_assignment(resident_id)
        self.conn.execute('DELETE FROM residents WHERE id=?', (resident_id,))
        self.conn.commit()



class LoginWindow(ctk.CTk):
    def __init__(self, on_success):
        super().__init__()
        self.on_success = on_success
        self.db = DB(DB_PATH)
        self.title('Hostel Management System - Admin Login')
        self.geometry('980x620')
        self.minsize(900, 580)
        self.resizable(True, True)
        self.configure(fg_color=COLORS['bg'])
        self.protocol('WM_DELETE_WINDOW', self.close_app)
        self.build_login()
        self.after(120, self.center_window)

    def center_window(self):
        self.update_idletasks()
        w, h = 980, 620
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(w, sw - 80)
        h = min(h, sh - 100)
        x = max(20, (sw - w) // 2)
        y = max(20, (sh - h) // 2)
        self.geometry(f'{w}x{h}+{x}+{y}')

    def build_login(self):
        # Professional split-panel login screen
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        hero = ctk.CTkFrame(self, fg_color=COLORS['sidebar'], corner_radius=0)
        hero.grid(row=0, column=0, sticky='nsew')

        hero_inner = ctk.CTkFrame(hero, fg_color='transparent')
        hero_inner.place(relx=0.5, rely=0.5, anchor='center')
        ctk.CTkLabel(hero_inner, text='⌂', text_color=COLORS['blue'],
                     font=ctk.CTkFont(size=76, weight='bold')).pack()
        ctk.CTkLabel(hero_inner, text='HOSTEL', font=ctk.CTkFont(size=34, weight='bold')).pack(pady=(4,0))
        ctk.CTkLabel(hero_inner, text='MANAGEMENT SYSTEM', text_color=COLORS['muted'],
                     font=ctk.CTkFont(size=14, weight='bold')).pack(pady=(0,22))
        ctk.CTkLabel(hero_inner, text='Secure. Simple. Professional.', text_color=COLORS['text'],
                     font=ctk.CTkFont(size=15)).pack()
        ctk.CTkLabel(hero_inner, text='Manage residents, rooms, fees and reports\nfrom one offline desktop application.',
                     text_color=COLORS['muted'], justify='center',
                     font=ctk.CTkFont(size=12)).pack(pady=(8,0))

        card_area = ctk.CTkFrame(self, fg_color=COLORS['bg'], corner_radius=0)
        card_area.grid(row=0, column=1, sticky='nsew')
        card = ctk.CTkFrame(card_area, fg_color=COLORS['panel'], border_width=1,
                            border_color=COLORS['border'], corner_radius=22)
        card.place(relx=0.5, rely=0.5, anchor='center', relwidth=0.78, relheight=0.84)

        ctk.CTkLabel(card, text='Welcome back', font=ctk.CTkFont(size=27, weight='bold')).pack(anchor='w', padx=42, pady=(30,4))
        ctk.CTkLabel(card, text='Sign in to continue to the administrator dashboard',
                     text_color=COLORS['muted'], font=ctk.CTkFont(size=12)).pack(anchor='w', padx=42, pady=(0,22))

        form = ctk.CTkFrame(card, fg_color='transparent')
        form.pack(fill='x', padx=42)
        ctk.CTkLabel(form, text='ADMIN USERNAME', text_color=COLORS['muted'], anchor='w',
                     font=ctk.CTkFont(size=10, weight='bold')).pack(fill='x')
        self.username = ctk.CTkEntry(form, height=46, placeholder_text='Enter username',
                                     corner_radius=10)
        self.username.pack(fill='x', pady=(6,18))
        self.username.insert(0, 'admin')

        ctk.CTkLabel(form, text='PASSWORD', text_color=COLORS['muted'], anchor='w',
                     font=ctk.CTkFont(size=10, weight='bold')).pack(fill='x')
        pass_row = ctk.CTkFrame(form, fg_color='transparent')
        pass_row.pack(fill='x', pady=(6,8))
        pass_row.grid_columnconfigure(0, weight=1)
        self.password = ctk.CTkEntry(pass_row, height=46, placeholder_text='Enter password',
                                      show='•', corner_radius=10)
        self.password.grid(row=0, column=0, sticky='ew')
        self.show_password = ctk.CTkButton(pass_row, text='Show', width=70, height=46,
                                            corner_radius=10, fg_color=COLORS['panel2'],
                                            hover_color=COLORS['border'], command=self.toggle_password)
        self.show_password.grid(row=0, column=1, padx=(8, 0))

        self.error_label = ctk.CTkLabel(form, text='', text_color=COLORS['red'],
                                        font=ctk.CTkFont(size=11, weight='bold'))
        self.error_label.pack(anchor='w', pady=(5,5))

        ctk.CTkButton(card, text='Sign In  →', height=48, corner_radius=10,
                      fg_color=COLORS['blue'], hover_color='#2563B5',
                      font=ctk.CTkFont(size=14, weight='bold'),
                      command=self.login).pack(fill='x', padx=42, pady=(10,8))
        ctk.CTkLabel(card, text='ADMIN ACCESS  •  OFFLINE  •  SQLITE',
                     text_color=COLORS['muted'], font=ctk.CTkFont(size=9, weight='bold')).pack(pady=(2,0))
        ctk.CTkLabel(card, text='Default username: admin', text_color=COLORS['muted'],
                     font=ctk.CTkFont(size=10)).pack(pady=(4,14))

        self.bind('<Return>', lambda e: self.login())
        self.password.focus_set()

    def toggle_password(self):
        if self.password.cget('show'):
            self.password.configure(show='')
            self.show_password.configure(text='Hide')
        else:
            self.password.configure(show='•')
            self.show_password.configure(text='Show')

    def login(self):
        username = self.username.get().strip()
        password = self.password.get()
        if not username or not password:
            self.error_label.configure(text='Username and password are required.')
            return
        if self.db.verify_admin(username, password):
            self.db.close()
            self.withdraw()
            self.after(50, self.open_dashboard)
        else:
            self.error_label.configure(text='Invalid admin username or password.')
            self.password.delete(0, 'end')
            self.password.focus_set()

    def open_dashboard(self):
        app = HostelApp(login_window=self)
        app.deiconify()
        app.lift()
        app.focus_force()
        self.dashboard = app

    def close_app(self):
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()


class HostelApp(ctk.CTk):
    def __init__(self, login_window=None):
        super().__init__()
        self.login_window = login_window
        self.title('Hostel Management System')
        self.geometry('1440x900')
        self.minsize(1180, 720)
        self.configure(fg_color=COLORS['bg'])
        self.db = DB(DB_PATH)
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        self.current_page = None
        self.nav_buttons = {}
        self.build_layout()
        self.show_dashboard()
        self.after(900, self.auto_backup_on_start)

    def build_layout(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=255, corner_radius=0, fg_color=COLORS['sidebar'])
        self.sidebar.grid(row=0, column=0, sticky='nsew')
        self.sidebar.grid_propagate(False)

        brand = ctk.CTkFrame(self.sidebar, fg_color='transparent')
        brand.pack(fill='x', padx=22, pady=(24, 22))
        ctk.CTkLabel(brand, text='⌂', font=ctk.CTkFont(size=42, weight='bold'),
                     text_color=COLORS['blue']).pack(side='left')
        btxt = ctk.CTkFrame(brand, fg_color='transparent')
        btxt.pack(side='left', padx=10)
        ctk.CTkLabel(btxt, text='HOSTEL', font=ctk.CTkFont(size=20, weight='bold')).pack(anchor='w')
        ctk.CTkLabel(btxt, text='MANAGEMENT', font=ctk.CTkFont(size=10, weight='bold'),
                     text_color=COLORS['muted']).pack(anchor='w')

        ctk.CTkLabel(self.sidebar, text='MAIN MENU', text_color=COLORS['muted'],
                     font=ctk.CTkFont(size=9, weight='bold')).pack(anchor='w', padx=22, pady=(0,7))
        nav = [
            ('dashboard', '⌂', 'Dashboard', self.show_dashboard),
            ('residents', '♟', 'Residents', self.show_residents),
            ('idcards', '▣', 'ID Cards', self.show_id_cards),
            ('import', '⇩', 'Excel Import', self.show_import),
            ('rooms', '▦', 'Rooms & Beds', self.show_rooms),
            ('fees', '₨', 'Fees Management', self.show_fees),
            ('reports', '▤', 'Reports & Exports', self.show_reports),
            ('backup', '◫', 'Backup & Restore', self.show_backup),
            ('complaints', '!', 'Complaints', self.show_complaints),
        ]
        for key, icon, label, cmd in nav:
            btn = ctk.CTkButton(self.sidebar, text=f'  {icon}    {label}', anchor='w', height=43,
                                corner_radius=10, fg_color='transparent', hover_color='#142B49',
                                font=ctk.CTkFont(size=13, weight='bold'), command=cmd)
            btn.pack(fill='x', padx=14, pady=3)
            self.nav_buttons[key] = btn

        spacer = ctk.CTkFrame(self.sidebar, fg_color='transparent')
        spacer.pack(fill='both', expand=True)
        ctk.CTkFrame(self.sidebar, height=1, fg_color=COLORS['border']).pack(fill='x', padx=20, pady=(8,14))
        admin_card = ctk.CTkFrame(self.sidebar, fg_color=COLORS['panel'], corner_radius=12,
                                  border_width=1, border_color=COLORS['border'])
        admin_card.pack(fill='x', padx=14, pady=(0,16))
        ctk.CTkLabel(admin_card, text='●  ADMINISTRATOR', text_color=COLORS['green'],
                     font=ctk.CTkFont(size=10, weight='bold')).pack(anchor='w', padx=13, pady=(12,2))
        ctk.CTkLabel(admin_card, text='Secure • Offline • SQLite', text_color=COLORS['muted'],
                     font=ctk.CTkFont(size=10)).pack(anchor='w', padx=13, pady=(0,12))

        self.main = ctk.CTkFrame(self, corner_radius=0, fg_color=COLORS['bg'])
        self.main.grid(row=0, column=1, sticky='nsew')
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self.main, height=78, fg_color=COLORS['panel'], corner_radius=0,
                              border_width=0)
        header.grid(row=0, column=0, sticky='ew')
        header.grid_columnconfigure(1, weight=1)
        self.page_title = ctk.CTkLabel(header, text='Dashboard', font=ctk.CTkFont(size=23, weight='bold'))
        self.page_title.grid(row=0, column=0, padx=28, pady=19, sticky='w')
        ctk.CTkLabel(header, text='●  Admin', text_color=COLORS['green'],
                     font=ctk.CTkFont(size=11, weight='bold')).grid(row=0, column=1, sticky='e', padx=(10,8))
        ctk.CTkButton(header, text='↪  Logout', width=100, height=35, corner_radius=9,
                      fg_color=COLORS['panel2'], hover_color=COLORS['red'],
                      command=self.logout).grid(row=0, column=2, padx=(0,22))

        self.content = ctk.CTkScrollableFrame(self.main, fg_color='transparent')
        self.content.grid(row=1, column=0, sticky='nsew', padx=20, pady=20)

    def clear_content(self, title):
        for w in self.content.winfo_children():
            w.destroy()
        self.page_title.configure(text=title)
        for k, b in self.nav_buttons.items():
            b.configure(fg_color='#173E80' if k == self.page_key else 'transparent')

    def stat_card(self, parent, title, value, subtitle, accent):
        card = ctk.CTkFrame(parent, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=16)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text=title.upper(), text_color=COLORS['muted'], font=ctk.CTkFont(size=11, weight='bold')).grid(row=0, column=0, padx=18, pady=(16, 3), sticky='w')
        ctk.CTkLabel(card, text=str(value), font=ctk.CTkFont(size=29, weight='bold'), text_color=accent).grid(row=1, column=0, padx=18, sticky='w')
        ctk.CTkLabel(card, text=subtitle, text_color=COLORS['muted'], font=ctk.CTkFont(size=11)).grid(row=2, column=0, padx=18, pady=(3, 16), sticky='w')
        return card

    def show_dashboard(self):
        self.page_key = 'dashboard'
        self.clear_content('Dashboard')
        d = self.db.dashboard()
        top = ctk.CTkFrame(self.content, fg_color='transparent')
        top.pack(fill='x', pady=(0, 16))
        ctk.CTkLabel(top, text=f"Welcome back 👋", font=ctk.CTkFont(size=28, weight='bold')).pack(anchor='w')
        ctk.CTkLabel(top, text='Everything you need to manage residents, rooms and hostel operations.', text_color=COLORS['muted']).pack(anchor='w', pady=(3, 0))

        cards = ctk.CTkFrame(self.content, fg_color='transparent')
        cards.pack(fill='x', pady=(0, 18))
        for i in range(4): cards.grid_columnconfigure(i, weight=1)
        self.stat_card(cards, 'Total Residents', d['total'], f"{d['students']} students • {d['employees']} employees • {d['workers']} workers", COLORS['blue']).grid(row=0, column=0, padx=5, sticky='ew')
        self.stat_card(cards, 'Occupied Beds', d['occupied'], f"{d['occupied']} / {d['beds']} beds", COLORS['green']).grid(row=0, column=1, padx=5, sticky='ew')
        self.stat_card(cards, 'Available Beds', d['available'], 'Ready for assignment', COLORS['orange']).grid(row=0, column=2, padx=5, sticky='ew')
        self.stat_card(cards, 'Total Rooms', d['rooms'], f"{d['complaints']} open complaints", COLORS['purple']).grid(row=0, column=3, padx=5, sticky='ew')

        lower = ctk.CTkFrame(self.content, fg_color='transparent')
        lower.pack(fill='both', expand=True)
        left = ctk.CTkFrame(lower, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=16)
        left.pack(side='left', fill='both', expand=True, padx=(0, 8))
        ctk.CTkLabel(left, text='Quick Actions', font=ctk.CTkFont(size=18, weight='bold')).pack(anchor='w', padx=20, pady=(18, 14))
        self.action_button(left, '＋  Add New Resident', COLORS['blue'], self.add_resident_dialog)
        self.action_button(left, '⇩  Import Google Forms Excel', COLORS['green'], self.show_import)
        self.action_button(left, '▦  Manage Rooms & Beds', COLORS['purple'], self.show_rooms)
        self.action_button(left, '▤  View Residents', COLORS['cyan'], self.show_residents)
        self.action_button(left, '💾  Backup Data', COLORS['orange'], self.create_backup)

        right = ctk.CTkFrame(lower, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=16)
        right.pack(side='right', fill='both', expand=True, padx=(8, 0))
        ctk.CTkLabel(right, text='System Overview', font=ctk.CTkFont(size=18, weight='bold')).pack(anchor='w', padx=20, pady=(18, 14))
        overview = [
            ('Students', d['students'], COLORS['blue']), ('Employees', d['employees'], COLORS['green']),
            ('Workers', d['workers'], COLORS['orange']), ('Unpaid Fees', f"Rs. {d['unpaid']:,.0f}", COLORS['red']),
            ('Open Complaints', d['complaints'], COLORS['purple'])
        ]
        for label, val, color in overview:
            row = ctk.CTkFrame(right, fg_color=COLORS['panel2'], corner_radius=10)
            row.pack(fill='x', padx=18, pady=5)
            ctk.CTkLabel(row, text='●', text_color=color, font=ctk.CTkFont(size=18)).pack(side='left', padx=12)
            ctk.CTkLabel(row, text=label, font=ctk.CTkFont(size=13, weight='bold')).pack(side='left')
            ctk.CTkLabel(row, text=str(val), font=ctk.CTkFont(size=13, weight='bold')).pack(side='right', padx=12)

    def action_button(self, parent, text, color, command):
        ctk.CTkButton(parent, text=text, height=48, fg_color=color, hover_color=color, corner_radius=10, command=command).pack(fill='x', padx=18, pady=6)

    def _copy_photo_to_storage(self, source, source_dir=None):
        source = str(source or '').strip()
        if not source:
            return None
        if source.lower().startswith(('http://', 'https://')):
            folder = os.path.join(BASE_DIR, 'resident_photos')
            os.makedirs(folder, exist_ok=True)
            ext = os.path.splitext(source.split('?')[0])[1].lower()
            if ext not in ('.jpg','.jpeg','.png','.gif','.webp'):
                ext = '.jpg'
            target = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
            try:
                req = urllib.request.Request(source, headers={'User-Agent':'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=15) as response, open(target, 'wb') as out:
                    out.write(response.read())
                return target
            except Exception:
                return source
        if not os.path.isabs(source) and source_dir:
            source = os.path.join(source_dir, source)
        source = os.path.abspath(source)
        if not os.path.isfile(source):
            return None
        ext = os.path.splitext(source)[1].lower()
        if ext not in ('.jpg','.jpeg','.png','.gif','.webp'):
            return None
        folder = os.path.join(BASE_DIR, 'resident_photos')
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
        shutil.copy2(source, target)
        return target

    def choose_resident_photo(self, entry, preview_label=None):
        path = filedialog.askopenfilename(title='Select Resident Photo', filetypes=[('Image Files','*.jpg *.jpeg *.png *.gif *.webp')])
        if not path:
            return
        entry.delete(0, 'end'); entry.insert(0, path)
        if preview_label:
            preview_label.configure(text=os.path.basename(path))

    def export_residents_pdf(self):
        rows = self.db.query("SELECT r.id,r.resident_id,r.card_id,r.name,r.phone,r.email,r.cnic,r.resident_type, r.department,r.joining_date,r.emergency_contact_name,r.emergency_contact_phone,r.status,r.photo_path, CASE WHEN hb.block_code IS NOT NULL THEN hb.block_code || ' / ' || rm.room_number || ' / Bed ' || b.bed_number ELSE '-' END AS room_label FROM residents r LEFT JOIN room_assignments ra ON ra.resident_id=r.id AND ra.status='Active' LEFT JOIN beds b ON b.id=ra.bed_id LEFT JOIN rooms rm ON rm.id=b.room_id LEFT JOIN hostel_blocks hb ON hb.id=rm.block_id ORDER BY r.id DESC")
        if not rows:
            messagebox.showwarning('No Residents','There are no resident records to export.',parent=self); return
        path=filedialog.asksaveasfilename(title='Export Residents to PDF',defaultextension='.pdf',filetypes=[('PDF Document','*.pdf')],initialfile=f'Hostel_Residents_Report_{datetime.now():%Y%m%d}.pdf')
        if not path: return
        try:
            doc=SimpleDocTemplate(path,pagesize=landscape(A4),rightMargin=20,leftMargin=20,topMargin=24,bottomMargin=24)
            styles=getSampleStyleSheet(); title=ParagraphStyle('ResidentReportTitle',parent=styles['Title'],alignment=TA_CENTER,fontSize=19,spaceAfter=8)
            story=[Paragraph('HOSTEL MANAGEMENT SYSTEM — RESIDENT REPORT',title),Paragraph(f'Generated: {datetime.now():%Y-%m-%d %H:%M}  •  Total Residents: {len(rows)}',styles['Normal']),Spacer(1,12)]
            data=[['Resident ID','Name','Type','Phone','Email','CNIC','Department','Room / Bed','Status','Photo']]
            for r in rows:
                data.append([str(r['resident_id'] or ''),str(r['name'] or '')[:22],str(r['resident_type'] or ''),str(r['phone'] or ''),str(r['email'] or '')[:24],str(r['cnic'] or ''),str(r['department'] or '')[:18],str(r['room_label'] or '-'),str(r['status'] or ''),'Yes' if r['photo_path'] else 'No'])
            table=Table(data,colWidths=[70,95,58,78,110,82,85,80,55,42],repeatRows=1)
            table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),pdf_colors.HexColor('#173E80')),('TEXTCOLOR',(0,0),(-1,0),pdf_colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),6.8),('GRID',(0,0),(-1,-1),0.3,pdf_colors.grey),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
            story += [table,Spacer(1,8),Paragraph('Generated from the local Hostel Management System database.',styles['Normal'])]
            doc.build(story)
            messagebox.showinfo('Export Complete',f'Resident PDF report exported successfully.\n\n{path}',parent=self)
        except Exception as e:
            messagebox.showerror('PDF Export Failed',str(e),parent=self)

    def show_residents(self):
        self.page_key = 'residents'
        self.clear_content('Residents')
        toolbar = ctk.CTkFrame(self.content, fg_color='transparent')
        toolbar.pack(fill='x', pady=(0, 12))
        search = ctk.CTkEntry(toolbar, placeholder_text='Search name, ID, phone, CNIC...', height=42)
        search.pack(side='left', fill='x', expand=True, padx=(0, 8))
        ctk.CTkButton(toolbar, text='↻ Refresh', width=100, height=42, command=lambda: load_rows()).pack(side='right', padx=4)
        ctk.CTkButton(toolbar, text='✎ Edit Selected', width=135, height=42, fg_color=COLORS['purple'], command=lambda: edit_selected()).pack(side='right', padx=4)
        ctk.CTkButton(toolbar, text='＋ Add Resident', width=140, height=42, command=self.add_resident_dialog).pack(side='right', padx=4)
        ctk.CTkButton(toolbar, text='⇩ Import Excel', width=140, height=42, fg_color=COLORS['green'], command=self.show_import).pack(side='right', padx=4)
        ctk.CTkButton(toolbar, text='PDF Report', width=120, height=42, fg_color=COLORS['purple'], command=self.export_residents_pdf).pack(side='right', padx=4)

        table_frame = ctk.CTkFrame(self.content, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=14)
        table_frame.pack(fill='both', expand=True)
        columns = ('id', 'name', 'type', 'department', 'phone', 'status', 'room')
        tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=22)
        headings = {'id':'Resident ID','name':'Name','type':'Type','department':'Department','phone':'Phone','status':'Status','room':'Room / Bed'}
        widths = {'id':145,'name':190,'type':90,'department':170,'phone':130,'status':90,'room':120}
        for c in columns:
            tree.heading(c, text=headings[c])
            tree.column(c, width=widths[c], anchor='w')
        tree.pack(fill='both', expand=True, padx=14, pady=(14, 8))

        footer = ctk.CTkFrame(table_frame, fg_color='transparent')
        footer.pack(fill='x', padx=14, pady=(0, 14))
        ctk.CTkLabel(footer, text='Tip: Double-click a resident to edit their details.', text_color=COLORS['muted']).pack(side='left')
        ctk.CTkButton(footer, text='🗑 Delete Selected', width=145, height=36, fg_color=COLORS['red'], hover_color='#D94550', command=lambda: delete_selected()).pack(side='right')

        def selected_db_id():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning('Select Resident', 'Please select a resident first.', parent=self)
                return None
            try:
                return int(sel[0])
            except Exception:
                return None

        def edit_selected():
            resident_id = selected_db_id()
            if resident_id:
                self.edit_resident_dialog(resident_id, on_saved=load_rows)

        def delete_selected():
            resident_id = selected_db_id()
            if not resident_id:
                return
            row = self.db.query('SELECT name, resident_id FROM residents WHERE id=?', (resident_id,))
            if not row:
                return
            r = row[0]
            if not messagebox.askyesno('Confirm Delete', f"Delete resident {r['name']} ({r['resident_id']})?\n\nAny active room/bed assignment will be released.", parent=self):
                return
            try:
                self.db.delete_resident(resident_id)
                load_rows()
                messagebox.showinfo('Deleted', 'Resident deleted successfully.', parent=self)
            except sqlite3.IntegrityError as e:
                messagebox.showerror('Delete Failed', str(e), parent=self)

        def load_rows(*_):
            term = search.get().strip()
            tree.delete(*tree.get_children())
            sql = '''SELECT r.id,r.resident_id,r.name,r.resident_type,r.department,r.phone,r.status,
                     CASE WHEN hb.block_code IS NOT NULL THEN hb.block_code || ' / ' || rm.room_number || ' / Bed ' || b.bed_number ELSE '-' END AS room_label
                     FROM residents r
                     LEFT JOIN room_assignments ra ON ra.resident_id=r.id AND ra.status='Active'
                     LEFT JOIN beds b ON b.id=ra.bed_id
                     LEFT JOIN rooms rm ON rm.id=b.room_id
                     LEFT JOIN hostel_blocks hb ON hb.id=rm.block_id'''
            params = []
            if term:
                sql += " WHERE r.resident_id LIKE ? OR r.name LIKE ? OR r.phone LIKE ? OR r.cnic LIKE ? OR r.email LIKE ?"
                params = [f'%{term}%'] * 5
            sql += ' ORDER BY r.id DESC'
            for r in self.db.query(sql, params):
                tree.insert('', 'end', iid=str(r['id']), values=(r['resident_id'], r['name'], r['resident_type'], r['department'] or '-', r['phone'], r['status'] or 'Active', r['room_label']))

        search.bind('<KeyRelease>', load_rows)
        tree.bind('<Double-1>', lambda _event: edit_selected())
        load_rows()

    def add_resident_dialog(self):
        """Compact add-resident form designed to fit on screen without scrolling."""
        win = ctk.CTkToplevel(self)
        win.title("Add New Resident")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        ww, wh = min(820, sw - 80), min(700, sh - 100)
        win.geometry(f"{ww}x{wh}")
        win.minsize(700, 640)
        win.grab_set()

        ctk.CTkLabel(win, text="Add New Resident", font=ctk.CTkFont(size=23, weight="bold")).pack(pady=(12,2))
        ctk.CTkLabel(win, text="Resident details + optional room / bed assignment", text_color=COLORS['muted']).pack(pady=(0,8))

        form = ctk.CTkFrame(win, fg_color="transparent")
        form.pack(fill="both", expand=True, padx=24, pady=(0,8))
        form.grid_columnconfigure(0, weight=1); form.grid_columnconfigure(1, weight=1)

        fields = {}
        basic = [
            ("Full Name", "name", 0, 0), ("Phone", "phone", 0, 1),
            ("Email", "email", 1, 0), ("CNIC", "cnic", 1, 1),
            ("Department / Program", "department", 2, 0), ("Joining Date", "joining_date", 2, 1),
            ("Emergency Contact Name", "emergency_contact_name", 3, 0), ("Emergency Contact Phone", "emergency_contact_phone", 3, 1),
        ]
        for label, key, row, col in basic:
            box = ctk.CTkFrame(form, fg_color="transparent")
            box.grid(row=row, column=col, sticky="ew", padx=6, pady=4)
            ctk.CTkLabel(box, text=label, anchor="w").pack(fill="x", pady=(0,2))
            if key == "joining_date":
                entry = DateEntry(box, date_pattern="yyyy-mm-dd", background="#3977FF", foreground="white", borderwidth=1)
                entry.pack(fill="x", ipady=5)
            else:
                if key == "department":
                    entry = ctk.CTkComboBox(box, values=["Select Resident Type First"], height=36, state="readonly")
                    entry.set("Select Resident Type First")
                else:
                    entry = ctk.CTkEntry(box, height=36)
                    entry.pack(fill="x")
                if key == "department":
                    entry.pack(fill="x")
            fields[key] = entry

        ctk.CTkLabel(form, text="Resident Photo", anchor="w").grid(row=4, column=0, sticky="w", padx=6, pady=(5,2))
        photo_row = ctk.CTkFrame(form, fg_color="transparent")
        photo_row.grid(row=5, column=0, columnspan=2, sticky="ew", padx=6, pady=(0,5))
        photo_row.grid_columnconfigure(0, weight=1)
        photo_entry = ctk.CTkEntry(photo_row, height=36, placeholder_text="Optional image path")
        photo_entry.grid(row=0, column=0, sticky="ew", padx=(0,6))
        photo_name = ctk.CTkLabel(photo_row, text="No photo", text_color=COLORS['muted'], width=100)
        photo_name.grid(row=0, column=1, padx=4)
        ctk.CTkButton(photo_row, text="Browse", width=80, height=36, command=lambda: self.choose_resident_photo(photo_entry, photo_name)).grid(row=0, column=2)

        type_box = ctk.CTkFrame(form, fg_color="transparent"); type_box.grid(row=6,column=0,sticky="ew",padx=6,pady=4)
        ctk.CTkLabel(type_box,text="Resident Type").pack(anchor="w")
        resident_type = ctk.CTkComboBox(type_box, values=["Student","Employee","Labour","Other"], height=36, state="readonly"); resident_type.set("Student"); resident_type.pack(fill="x")
        department_lists = {
            "Student": ["Computer Science","Information Technology","Software Engineering","Electrical Engineering","Electronics Engineering","Mechanical Engineering","Civil Engineering","Architecture","Business Administration","Accounting & Finance","Commerce","Economics","English","Education","Law","Pharmacy","Nursing","Medical / MBBS","Human Resources","Marketing","Other"],
            "Employee": ["Administration","Accounts & Finance","Human Resources","Admissions","IT / Computer Support","Security","Transport","Mess / Kitchen","Housekeeping","Maintenance","Management","Other"],
            "Labour": ["Cleaning","Kitchen / Mess","Laundry","Maintenance","Gardening","Security Support","Loading / Shifting","General Support","Other"],
            "Other": ["Other"]
        }
        custom_department = {"entry": None}
        def refresh_department(*_):
            typ_value = resident_type.get().strip()
            values = department_lists.get(typ_value, ["Other"])
            fields["department"].configure(values=values, state="readonly")
            fields["department"].set(values[0])
        resident_type.configure(command=refresh_department)
        refresh_department()

        status_box = ctk.CTkFrame(form, fg_color="transparent"); status_box.grid(row=6,column=1,sticky="ew",padx=6,pady=4)
        ctk.CTkLabel(status_box,text="Status").pack(anchor="w")
        status = ctk.CTkComboBox(status_box, values=["Active","Inactive","Suspended"], height=36, state="readonly"); status.set("Active"); status.pack(fill="x")

        assignment = ctk.CTkFrame(form, fg_color=COLORS['panel'], corner_radius=10)
        assignment.grid(row=7,column=0,columnspan=2,sticky="ew",padx=6,pady=(8,4))
        for i, label in enumerate(("Block", "Room", "Available Bed")):
            ctk.CTkLabel(assignment,text=label).grid(row=0,column=i,padx=8,pady=(8,3),sticky="w")
            assignment.grid_columnconfigure(i,weight=1)
        blocks=self.db.list_blocks(); block_map={}; block_values=["No assignment"]
        for b in blocks:
            display=f"{b['block_code']} — {b['block_name']}"; block_values.append(display); block_map[display]=b['block_code']
        block_entry=ctk.CTkComboBox(assignment,values=block_values,height=34,state="readonly"); block_entry.set("No assignment")
        room_entry=ctk.CTkComboBox(assignment,values=["No assignment"],height=34,state="readonly"); room_entry.set("No assignment")
        bed_entry=ctk.CTkComboBox(assignment,values=["No assignment"],height=34,state="readonly"); bed_entry.set("No assignment")
        for i,e in enumerate((block_entry,room_entry,bed_entry)): e.grid(row=1,column=i,padx=8,pady=(0,9),sticky="ew")

        def load_beds(*_):
            code=block_map.get(block_entry.get().strip()); room=room_entry.get().strip()
            if not code or room in ("No assignment","No rooms available"):
                bed_entry.configure(values=["No assignment"]); bed_entry.set("No assignment"); return
            rows=self.db.query("SELECT be.bed_number FROM beds be JOIN rooms r ON r.id=be.room_id JOIN hostel_blocks b ON b.id=r.block_id WHERE b.block_code=? AND r.room_number=? AND be.is_occupied=0 ORDER BY CAST(be.bed_number AS INTEGER), be.bed_number",(code,room))
            vals=[str(r['bed_number']) for r in rows] or ["No beds available"]
            bed_entry.configure(values=vals); bed_entry.set(vals[0])
        def load_rooms(*_):
            code=block_map.get(block_entry.get().strip())
            if not code:
                room_entry.configure(values=["No assignment"]); room_entry.set("No assignment"); load_beds(); return
            rows=self.db.query("SELECT r.room_number FROM rooms r JOIN hostel_blocks b ON b.id=r.block_id WHERE b.block_code=? ORDER BY r.room_number",(code,))
            vals=[str(r['room_number']) for r in rows] or ["No rooms available"]
            room_entry.configure(values=vals); room_entry.set(vals[0]); load_beds()
        block_entry.configure(command=load_rooms); room_entry.configure(command=load_beds)

        def save_resident():
            data={k:e.get().strip() for k,e in fields.items() if k!="joining_date"}
            data["joining_date"]=fields["joining_date"].get_date().strftime("%Y-%m-%d")
            data["resident_type"]=resident_type.get().strip(); data["status"]=status.get().strip()
            if data.get("department") == "Other" or data["resident_type"] == "Other":
                custom = simpledialog.askstring("Custom Department", "Enter Department / Work Area:", parent=win, initialvalue="" if data.get("department") == "Other" else data.get("department", ""))
                if custom is None or not custom.strip():
                    messagebox.showerror("Required Field", "Please enter a custom department / work area.", parent=win); return
                data["department"] = custom.strip()
            data["photo_path"]=self._copy_photo_to_storage(photo_entry.get().strip()) if photo_entry.get().strip() else None
            if not data["name"] or not data["phone"]:
                messagebox.showerror("Required Field","Full Name and Phone are required.",parent=win); return
            try:
                if data["email"] and self.db.scalar("SELECT COUNT(*) FROM residents WHERE email=?",(data["email"],)):
                    messagebox.showerror("Duplicate Email","This email is already registered.",parent=win); return
                if data["cnic"] and self.db.scalar("SELECT COUNT(*) FROM residents WHERE cnic=?",(data["cnic"],)):
                    messagebox.showerror("Duplicate CNIC","This CNIC is already registered.",parent=win); return
                resident_db_id,resident_id=self.db.add_resident(data)
                code=block_map.get(block_entry.get().strip()); room=room_entry.get().strip(); bed=bed_entry.get().strip()
                if code and room not in ("No assignment","No rooms available") and bed not in ("No assignment","No beds available"):
                    ok,msg=self.db.assign(resident_db_id,room,bed,code)
                    if not ok:
                        self.db.conn.execute("DELETE FROM residents WHERE id=?",(resident_db_id,)); self.db.conn.commit()
                        messagebox.showerror("Resident Not Added",f"Room/bed assignment failed.\n\nReason: {msg}",parent=win); return
                messagebox.showinfo("Resident Added",f"Resident added successfully.\n\nResident ID: {resident_id}",parent=win)
                win.destroy()
                if hasattr(self,'show_residents'): self.show_residents()
            except Exception as e:
                messagebox.showerror("Save Failed",str(e),parent=win)

        ctk.CTkButton(win,text="Save Resident",height=42,fg_color=COLORS['green'],command=save_resident).pack(fill="x",padx=30,pady=(4,14))
        win.bind("<Return>", lambda _e: save_resident())
        win.after(100, lambda: fields['name'].focus_set())

    def edit_resident_dialog(self, resident_id, on_saved=None):
        row = self.db.query('SELECT * FROM residents WHERE id=?', (resident_id,))
        if not row:
            messagebox.showerror('Not Found', 'Resident record was not found.', parent=self)
            return
        resident = row[0]
        assignment = self.db.resident_assignment(resident_id)

        win = ctk.CTkToplevel(self)
        win.title(f"Edit Resident • {resident['resident_id']}")
        win.geometry('620x790')
        win.minsize(580, 720)
        win.grab_set()

        ctk.CTkLabel(win, text='Edit Resident', font=ctk.CTkFont(size=24, weight='bold')).pack(pady=(20, 3))
        ctk.CTkLabel(win, text=f"{resident['resident_id']}  •  Card {resident['card_id']}", text_color=COLORS['muted']).pack(pady=(0, 12))

        form = ctk.CTkScrollableFrame(win, fg_color='transparent')
        form.pack(fill='both', expand=True, padx=24, pady=(0, 8))
        fields = {}
        for label, key in [('Full Name','name'),('Phone','phone'),('Email','email'),('CNIC','cnic'),('Department / Program','department'),('Joining Date','joining_date'),('Emergency Contact Name','emergency_contact_name'),('Emergency Contact Phone','emergency_contact_phone')]:
            ctk.CTkLabel(form, text=label, anchor='w').pack(fill='x', pady=(7,2))
            if key == 'department':
                e = ctk.CTkComboBox(form, values=["Other"], height=38, state='readonly')
            else:
                e = ctk.CTkEntry(form, height=38)
            e.pack(fill='x')
            value = resident[key] or ''
            if key == 'joining_date' and value:
                value = str(value).split('T')[0]
            if key == 'department':
                e.set(value if value else 'Other')
            else:
                e.insert(0, value)
            fields[key] = e

        ctk.CTkLabel(form, text='Resident Photo', anchor='w').pack(fill='x', pady=(10,2))
        photo_row=ctk.CTkFrame(form, fg_color='transparent'); photo_row.pack(fill='x', pady=(0,8))
        photo_entry=ctk.CTkEntry(photo_row, height=38, placeholder_text='Optional image path')
        photo_entry.pack(side='left', fill='x', expand=True, padx=(0,6))
        if resident['photo_path']:
            photo_entry.insert(0, resident['photo_path'])
        photo_name=ctk.CTkLabel(photo_row, text=os.path.basename(resident['photo_path']) if resident['photo_path'] else 'No photo', text_color=COLORS['muted'], width=100)
        photo_name.pack(side='right', padx=4)
        ctk.CTkButton(photo_row, text='Browse', width=80, height=38, command=lambda: self.choose_resident_photo(photo_entry, photo_name)).pack(side='right', padx=4)

        ctk.CTkLabel(form, text='Resident Type', anchor='w').pack(fill='x', pady=(7,2))
        typ = ctk.CTkComboBox(form, values=['Student','Employee','Labour','Other'], height=38, state='readonly')
        typ.set(resident['resident_type'] or 'Student'); typ.pack(fill='x')
        edit_department_lists = {
            'Student': ["Computer Science","Information Technology","Software Engineering","Electrical Engineering","Electronics Engineering","Mechanical Engineering","Civil Engineering","Architecture","Business Administration","Accounting & Finance","Commerce","Economics","English","Education","Law","Pharmacy","Nursing","Medical / MBBS","Human Resources","Marketing","Other"],
            'Employee': ["Administration","Accounts & Finance","Human Resources","Admissions","IT / Computer Support","Security","Transport","Mess / Kitchen","Housekeeping","Maintenance","Management","Other"],
            'Labour': ["Cleaning","Kitchen / Mess","Laundry","Maintenance","Gardening","Security Support","Loading / Shifting","General Support","Other"],
            'Other': ["Other"]
        }
        def refresh_edit_department(*_):
            vals = edit_department_lists.get(typ.get().strip(), ['Other'])
            fields['department'].configure(values=vals, state='readonly')
            current = (resident['department'] or '').strip()
            fields['department'].set(current if current in vals else 'Other')
        typ.configure(command=refresh_edit_department)
        refresh_edit_department()

        ctk.CTkLabel(form, text='Status', anchor='w').pack(fill='x', pady=(7,2))
        status = ctk.CTkComboBox(form, values=['Active','Inactive','Suspended'], height=38)
        status.set(resident['status'] or 'Active'); status.pack(fill='x')

        ctk.CTkLabel(form, text='Room / Bed Assignment', font=ctk.CTkFont(size=15, weight='bold')).pack(anchor='w', pady=(18,6))
        assignment_box = ctk.CTkFrame(form, fg_color=COLORS['panel'], corner_radius=10)
        assignment_box.pack(fill='x')
        ctk.CTkLabel(assignment_box, text='Block Code').grid(row=0,column=0,padx=10,pady=(12,4),sticky='w')
        ctk.CTkLabel(assignment_box, text='Room').grid(row=0,column=1,padx=10,pady=(12,4),sticky='w')
        ctk.CTkLabel(assignment_box, text='Bed').grid(row=0,column=2,padx=10,pady=(12,4),sticky='w')
        block_e=ctk.CTkEntry(assignment_box,height=36,placeholder_text='e.g. A')
        room_e=ctk.CTkEntry(assignment_box,height=36,placeholder_text='e.g. 101')
        bed_e=ctk.CTkEntry(assignment_box,height=36,placeholder_text='e.g. 1')
        block_e.grid(row=1,column=0,padx=10,pady=(0,12),sticky='ew')
        room_e.grid(row=1,column=1,padx=10,pady=(0,12),sticky='ew')
        bed_e.grid(row=1,column=2,padx=10,pady=(0,12),sticky='ew')
        for i in range(3): assignment_box.grid_columnconfigure(i,weight=1)
        if assignment:
            block_e.insert(0, assignment['block_code'] or '')
            room_e.insert(0, assignment['room_number'] or '')
            bed_e.insert(0, assignment['bed_number'] or '')
        ctk.CTkLabel(form, text='Leave all 3 room fields empty to release the current assignment. Fill all 3 to assign/move the resident.', text_color=COLORS['muted'], wraplength=520, justify='left').pack(anchor='w', pady=(5, 10))

        def save():
            data = {k:v.get().strip() for k,v in fields.items()}
            data['resident_type'] = typ.get()
            data['status'] = status.get()
            if data.get('department') == 'Other' or data['resident_type'] == 'Other':
                custom = simpledialog.askstring('Custom Department', 'Enter Department / Work Area:', parent=win, initialvalue='' if data.get('department') == 'Other' else data.get('department',''))
                if custom is None or not custom.strip():
                    messagebox.showerror('Required', 'Please enter a custom department / work area.', parent=win); return
                data['department'] = custom.strip()
            if photo_entry.get().strip() != (resident['photo_path'] or ''):
                data['photo_path'] = self._copy_photo_to_storage(photo_entry.get().strip()) if photo_entry.get().strip() else None
            else:
                data['photo_path'] = resident['photo_path']
            if not data['name'] or not data['phone']:
                messagebox.showerror('Required', 'Name and Phone are required.', parent=win); return
            if data['joining_date']:
                try:
                    data['joining_date'] = pd.to_datetime(data['joining_date']).isoformat()
                except Exception:
                    messagebox.showerror('Invalid Date', 'Joining Date must be a valid date (for example 2026-09-26).', parent=win); return
            else:
                data['joining_date'] = resident['joining_date']
            block, room, bed = block_e.get().strip(), room_e.get().strip(), bed_e.get().strip()
            if any((block, room, bed)) and not all((block, room, bed)):
                messagebox.showerror('Room Assignment', 'For room assignment, enter Block Code, Room and Bed together.', parent=win); return
            try:
                duplicate = self.db.scalar('SELECT COUNT(*) FROM residents WHERE id<>? AND email=?', (resident_id, data['email'])) if data['email'] else 0
                if duplicate:
                    messagebox.showerror('Duplicate Email', 'This email is already used by another resident.', parent=win); return
                duplicate = self.db.scalar('SELECT COUNT(*) FROM residents WHERE id<>? AND cnic=?', (resident_id, data['cnic'])) if data['cnic'] else 0
                if duplicate:
                    messagebox.showerror('Duplicate CNIC', 'This CNIC is already used by another resident.', parent=win); return
                self.db.update_resident(resident_id, data)
                if all((block, room, bed)):
                    ok, msg = self.db.move_assignment(resident_id, room, bed, block)
                    if not ok:
                        messagebox.showwarning('Saved, Assignment Not Changed', f'Resident details were saved, but room/bed was not updated.\n\nReason: {msg}', parent=win)
                        if on_saved: on_saved()
                        win.destroy(); return
                else:
                    if assignment:
                        self.db.remove_assignment(resident_id)
                        self.db.conn.commit()
                if on_saved: on_saved()
                messagebox.showinfo('Updated', 'Resident details updated successfully.', parent=win)
                win.destroy()
            except sqlite3.IntegrityError as e:
                messagebox.showerror('Update Failed', str(e), parent=win)
            except Exception as e:
                messagebox.showerror('Update Failed', str(e), parent=win)

        buttons=ctk.CTkFrame(win,fg_color='transparent')
        buttons.pack(fill='x', padx=24, pady=(4,20))
        ctk.CTkButton(buttons,text='Cancel',height=44,fg_color=COLORS['panel2'],command=win.destroy).pack(side='left',fill='x',expand=True,padx=(0,6))
        ctk.CTkButton(buttons,text='Save Changes',height=44,fg_color=COLORS['blue'],command=save).pack(side='left',fill='x',expand=True,padx=(6,0))

    def show_import(self):
        self.page_key = 'import'
        self.clear_content('Excel Import Center')
        hero = ctk.CTkFrame(self.content, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=18)
        hero.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(hero, text='Google Forms → Excel → Hostel', font=ctk.CTkFont(size=25, weight='bold')).pack(anchor='w', padx=24, pady=(20, 4))
        ctk.CTkLabel(hero, text='Export responses from Google Forms / Google Sheets as .xlsx, select the file, and the system will map fields automatically.', text_color=COLORS['muted'], wraplength=950, justify='left').pack(anchor='w', padx=24, pady=(0, 18))

        controls = ctk.CTkFrame(self.content, fg_color='transparent')
        controls.pack(fill='x')
        ctk.CTkButton(controls, text='⇩  Select Excel File', height=46, width=190, fg_color=COLORS['green'], command=self.import_excel).pack(side='left')
        ctk.CTkButton(controls, text='＋  Download Template', height=46, width=190, command=self.export_template).pack(side='left', padx=10)
        self.import_status = ctk.CTkLabel(controls, text='No file selected', text_color=COLORS['muted'])
        self.import_status.pack(side='left', padx=10)

        box = ctk.CTkFrame(self.content, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=16)
        box.pack(fill='both', expand=True, pady=16)
        ctk.CTkLabel(box, text='Supported information', font=ctk.CTkFont(size=18, weight='bold')).pack(anchor='w', padx=22, pady=(18, 10))
        info = 'Name • Phone • Email • CNIC • Student/Employee/Worker • Department/Program • Joining Date • Emergency Contact • Block • Room • Bed • Status'
        ctk.CTkLabel(box, text=info, text_color=COLORS['muted'], wraplength=1000, justify='left').pack(anchor='w', padx=22)
        ctk.CTkLabel(box, text='Required: Name + Phone + Resident Type', text_color=COLORS['green'], font=ctk.CTkFont(weight='bold')).pack(anchor='w', padx=22, pady=14)

    def import_excel(self):
        path = filedialog.askopenfilename(title='Select Google Forms Excel', filetypes=[('Excel files','*.xlsx *.xls'),('CSV files','*.csv')])
        if not path: return
        try:
            df = pd.read_csv(path) if path.lower().endswith('.csv') else pd.read_excel(path)
            mapping = detect_columns(df.columns)
            missing = [x for x in ('name','phone','resident_type') if x not in mapping]
            if missing:
                messagebox.showerror('Missing Columns', 'Could not detect required columns: ' + ', '.join(missing)); return
            created = skipped = assigned = 0
            errors = []
            for idx, row in df.iterrows():
                row_no = idx + 2
                def val(key):
                    col = mapping.get(key)
                    if not col: return ''
                    v = row.get(col)
                    if pd.isna(v): return ''
                    return str(v).strip()
                name, phone = val('name'), val('phone')
                raw_type = val('resident_type').lower()
                typ = {'student':'Student','employee':'Employee','worker':'Labour','labour':'Labour','labor':'Labour'}.get(raw_type, raw_type.title())
                if not name or not phone or typ not in ('Student','Employee','Worker'):
                    errors.append(f'Row {row_no}: invalid name/phone/type'); continue
                email, cnic = val('email') or None, val('cnic') or None
                if email and self.db.scalar('SELECT COUNT(*) FROM residents WHERE email=?', (email,)):
                    skipped += 1; continue
                if cnic and self.db.scalar('SELECT COUNT(*) FROM residents WHERE cnic=?', (cnic,)):
                    skipped += 1; continue
                join = val('joining_date')
                try:
                    if join: join = pd.to_datetime(join).isoformat()
                except Exception: errors.append(f'Row {row_no}: invalid joining date'); continue
                raw_photo = val('photo')
                photo_path = self._copy_photo_to_storage(raw_photo, os.path.dirname(path)) if raw_photo else None
                data = {'name':name[:100], 'phone':phone[:15], 'email':email[:120] if email else None,
                        'cnic':cnic[:15] if cnic else None, 'resident_type':typ,
                        'department':val('department')[:100] or None, 'joining_date':join,
                        'emergency_contact_name':val('emergency_contact_name')[:100] or None,
                        'emergency_contact_phone':val('emergency_contact_phone')[:15] or None,
                        'status': val('status').title() if val('status').lower() in ('active','inactive','suspended') else 'Active',
                        'photo_path': photo_path}
                try:
                    rid, _ = self.db.add_resident(data); created += 1
                    room, bed, block = val('room_number'), val('bed_number'), val('block_code')
                    if room and bed:
                        ok, _msg = self.db.assign(rid, room, bed, block)
                        if ok: assigned += 1
                except sqlite3.IntegrityError as e:
                    errors.append(f'Row {row_no}: {e}')
            self.import_status.configure(text=f'Imported {created} • Skipped {skipped} • Assigned {assigned} • Errors {len(errors)}')
            msg = f'Import completed.\n\nAdded: {created}\nSkipped duplicates: {skipped}\nRoom/bed assigned: {assigned}\nErrors: {len(errors)}'
            if errors: msg += '\n\n' + '\n'.join(errors[:8])
            messagebox.showinfo('Import Complete', msg)
        except Exception as e:
            messagebox.showerror('Import Error', str(e))

    def export_template(self):
        path = filedialog.asksaveasfilename(title='Save Excel Template', defaultextension='.xlsx', filetypes=[('Excel file','*.xlsx')], initialfile='Hostel_Google_Forms_Import_Template.xlsx')
        if not path: return
        cols = ['Name','Phone','Email','CNIC','Resident Type','Department','Joining Date','Emergency Contact Name','Emergency Contact Phone','Status','Block Code','Room Number','Bed Number','Photo Path']
        pd.DataFrame(columns=cols).to_excel(path, index=False)
        messagebox.showinfo('Template Ready', 'Excel template saved successfully.')

    def show_rooms(self):
        self.page_key = 'rooms'; self.clear_content('Rooms & Beds')
        top=ctk.CTkFrame(self.content,fg_color='transparent'); top.pack(fill='x',pady=(0,14))
        ctk.CTkLabel(top,text='Blocks, Rooms & Beds',font=ctk.CTkFont(size=23,weight='bold')).pack(side='left')
        ctk.CTkButton(top,text='＋ Add Block',width=130,height=40,fg_color=COLORS['purple'],command=self.add_block_dialog).pack(side='right',padx=5)
        ctk.CTkButton(top,text='＋ Add Room',width=130,height=40,fg_color=COLORS['blue'],command=self.add_room_dialog).pack(side='right',padx=5)
        blocks=self.db.list_blocks()
        if not blocks:
            e=ctk.CTkFrame(self.content,fg_color=COLORS['panel'],corner_radius=14); e.pack(fill='x',pady=10)
            ctk.CTkLabel(e,text='No blocks yet',font=ctk.CTkFont(size=18,weight='bold')).pack(pady=(22,4))
            ctk.CTkLabel(e,text='First add a hostel block, then create rooms and beds inside it.',text_color=COLORS['muted']).pack(pady=(0,22))
        for b in blocks:
            card=ctk.CTkFrame(self.content,fg_color=COLORS['panel'],border_width=1,border_color=COLORS['border'],corner_radius=14); card.pack(fill='x',pady=6)
            head=ctk.CTkFrame(card,fg_color='transparent'); head.pack(fill='x',padx=16,pady=(12,6))
            ctk.CTkLabel(head,text=f"{b['block_name']}  •  {b['block_code']}",font=ctk.CTkFont(size=16,weight='bold')).pack(side='left')
            ctk.CTkButton(head,text='Delete Block',width=105,height=30,fg_color=COLORS['red'],command=lambda bid=b['id']:self.delete_block_action(bid)).pack(side='right')
            rooms=self.db.query('SELECT id,room_number,floor,room_type,total_beds,occupied_beds FROM rooms WHERE block_id=? ORDER BY room_number',(b['id'],))
            if not rooms: ctk.CTkLabel(card,text='No rooms in this block.',text_color=COLORS['muted']).pack(anchor='w',padx=20,pady=(0,14))
            for r in rooms:
                pct=(r['occupied_beds']/r['total_beds']*100) if r['total_beds'] else 0
                row=ctk.CTkFrame(card,fg_color=COLORS['panel2'],corner_radius=10); row.pack(fill='x',padx=14,pady=4)
                ctk.CTkLabel(row,text=f"Room {r['room_number']}",font=ctk.CTkFont(weight='bold')).pack(side='left',padx=14,pady=11)
                ctk.CTkLabel(row,text=f"Floor {r['floor']}  |  {r['room_type']}",text_color=COLORS['muted']).pack(side='left',padx=10)
                ctk.CTkLabel(row,text=f"{r['occupied_beds']} / {r['total_beds']} occupied ({pct:.0f}%)",text_color=COLORS['red'] if pct>=100 else COLORS['green'],font=ctk.CTkFont(weight='bold')).pack(side='right',padx=10)
                ctk.CTkButton(row,text='Edit',width=65,height=30,fg_color=COLORS['purple'],command=lambda rid=r['id']:self.edit_room_dialog(rid)).pack(side='right',padx=(0,6))
                ctk.CTkButton(row,text='Delete',width=72,height=30,fg_color=COLORS['red'],command=lambda rid=r['id']:self.delete_room_action(rid)).pack(side='right',padx=(0,10))

    def add_block_dialog(self):
        win=ctk.CTkToplevel(self); win.title('Add Hostel Block'); win.geometry('430x330'); win.transient(self); win.grab_set()
        ctk.CTkLabel(win,text='Add Hostel Block',font=ctk.CTkFont(size=22,weight='bold')).pack(pady=(24,18))
        f=ctk.CTkFrame(win,fg_color='transparent'); f.pack(fill='x',padx=25)
        ctk.CTkLabel(f,text='Block Name').pack(anchor='w'); name=ctk.CTkEntry(f,height=42,placeholder_text='e.g. Boys Hostel A'); name.pack(fill='x',pady=(4,12))
        ctk.CTkLabel(f,text='Block Code').pack(anchor='w'); code=ctk.CTkEntry(f,height=42,placeholder_text='e.g. A'); code.pack(fill='x',pady=(4,16))
        def save():
            n,c=name.get().strip(),code.get().strip()
            if not n or not c: messagebox.showwarning('Required','Block name and code are required.',parent=win); return
            try: self.db.add_block(n,c); win.destroy(); self.show_rooms()
            except sqlite3.IntegrityError: messagebox.showerror('Duplicate','Block code already exists.',parent=win)
        b=ctk.CTkFrame(win,fg_color='transparent'); b.pack(fill='x',padx=25,pady=5)
        ctk.CTkButton(b,text='Cancel',command=win.destroy,fg_color=COLORS['panel2']).pack(side='left',fill='x',expand=True,padx=(0,5))
        ctk.CTkButton(b,text='Save Block',command=save,fg_color=COLORS['blue']).pack(side='left',fill='x',expand=True,padx=(5,0))

    def add_room_dialog(self):
        blocks=self.db.list_blocks()
        if not blocks: messagebox.showwarning('Add Block First','Please create a hostel block before adding a room.'); return
        win=ctk.CTkToplevel(self); win.title('Add Room'); win.geometry('500x520'); win.transient(self); win.grab_set()
        ctk.CTkLabel(win,text='Add Room & Beds',font=ctk.CTkFont(size=22,weight='bold')).pack(pady=(22,16))
        f=ctk.CTkFrame(win,fg_color='transparent'); f.pack(fill='x',padx=25)
        ctk.CTkLabel(f,text='Block').pack(anchor='w'); choices=[f"{b['block_code']} — {b['block_name']}" for b in blocks]; bmap={choices[i]:blocks[i]['id'] for i in range(len(blocks))}; bv=tk.StringVar(value=choices[0]); ctk.CTkComboBox(f,variable=bv,values=choices,height=40).pack(fill='x',pady=(4,12))
        def field(label,ph=''):
            ctk.CTkLabel(f,text=label).pack(anchor='w'); e=ctk.CTkEntry(f,height=40,placeholder_text=ph); e.pack(fill='x',pady=(4,10)); return e
        room=field('Room Number','e.g. 101'); floor=field('Floor','e.g. Ground / 1')
        ctk.CTkLabel(f,text='Room Type').pack(anchor='w'); typ=ctk.CTkComboBox(f,values=['Standard','VIP','Single','Double','Shared'],height=40); typ.set('Standard'); typ.pack(fill='x',pady=(4,10))
        beds=field('Total Beds','e.g. 4')
        def save():
            try: total=int(beds.get().strip())
            except: messagebox.showwarning('Invalid','Total beds must be a whole number.',parent=win); return
            if total<1 or total>50: messagebox.showwarning('Invalid','Beds must be between 1 and 50.',parent=win); return
            if not room.get().strip(): messagebox.showwarning('Required','Room number is required.',parent=win); return
            try: self.db.add_room(bmap[bv.get()],room.get(),floor.get(),typ.get(),total); win.destroy(); self.show_rooms()
            except sqlite3.IntegrityError: messagebox.showerror('Duplicate','This room already exists in the selected block.',parent=win)
        ctk.CTkButton(win,text='Save Room & Create Beds',height=44,command=save,fg_color=COLORS['blue']).pack(fill='x',padx=25,pady=10)
        ctk.CTkButton(win,text='Cancel',height=40,command=win.destroy,fg_color=COLORS['panel2']).pack(fill='x',padx=25)

    def edit_room_dialog(self, room_id):
        row=self.db.query("SELECT r.*,hb.block_code,hb.block_name FROM rooms r JOIN hostel_blocks hb ON hb.id=r.block_id WHERE r.id=?",(room_id,))
        if not row:
            messagebox.showerror('Not Found','Room record was not found.',parent=self); return
        room=row[0]; blocks=self.db.list_blocks()
        win=ctk.CTkToplevel(self); win.title(f'Edit Room {room["room_number"]}'); win.geometry('500x560'); win.transient(self); win.grab_set()
        ctk.CTkLabel(win,text='Edit Room & Beds',font=ctk.CTkFont(size=22,weight='bold')).pack(pady=(22,16))
        f=ctk.CTkFrame(win,fg_color='transparent'); f.pack(fill='x',padx=25)
        choices=[f"{b['block_code']} — {b['block_name']}" for b in blocks]; bmap={choices[i]:blocks[i]['id'] for i in range(len(blocks))}; current=f"{room['block_code']} — {room['block_name']}"
        ctk.CTkLabel(f,text='Block').pack(anchor='w'); bv=tk.StringVar(value=current); ctk.CTkComboBox(f,variable=bv,values=choices,height=40).pack(fill='x',pady=(4,12))
        def field(label,value='',ph=''):
            ctk.CTkLabel(f,text=label).pack(anchor='w'); e=ctk.CTkEntry(f,height=40,placeholder_text=ph); e.insert(0,str(value or '')); e.pack(fill='x',pady=(4,10)); return e
        room_e=field('Room Number',room['room_number'],'e.g. 101'); floor_e=field('Floor',room['floor'],'e.g. Ground / 1')
        ctk.CTkLabel(f,text='Room Type').pack(anchor='w'); typ=ctk.CTkComboBox(f,values=['Standard','VIP','Single','Double','Shared'],height=40); typ.set(room['room_type'] or 'Standard'); typ.pack(fill='x',pady=(4,10))
        beds_e=field('Total Beds',room['total_beds'],'e.g. 4')
        ctk.CTkLabel(f,text=f"Currently occupied beds: {room['occupied_beds']}",text_color=COLORS['muted']).pack(anchor='w',pady=(0,12))
        def save():
            try: total=int(beds_e.get().strip())
            except: messagebox.showwarning('Invalid','Total beds must be a whole number.',parent=win); return
            if total<1 or total>50: messagebox.showwarning('Invalid','Beds must be between 1 and 50.',parent=win); return
            if not room_e.get().strip(): messagebox.showwarning('Required','Room number is required.',parent=win); return
            try:
                self.db.update_room(room_id,bmap[bv.get()],room_e.get().strip(),floor_e.get().strip(),typ.get(),total)
                win.destroy(); self.show_rooms()
            except sqlite3.IntegrityError: messagebox.showerror('Duplicate','This room already exists in the selected block.',parent=win)
            except Exception as e: messagebox.showerror('Update Failed',str(e),parent=win)
        ctk.CTkButton(win,text='Save Room Changes',height=44,command=save,fg_color=COLORS['blue']).pack(fill='x',padx=25,pady=10)
        ctk.CTkButton(win,text='Cancel',height=40,command=win.destroy,fg_color=COLORS['panel2']).pack(fill='x',padx=25)

    def delete_block_action(self,block_id):
        if not messagebox.askyesno('Delete Block','Delete this empty block?',parent=self): return
        ok,msg=self.db.delete_block(block_id)
        if not ok: messagebox.showwarning('Cannot Delete',msg,parent=self)
        self.show_rooms()

    def delete_room_action(self,room_id):
        if not messagebox.askyesno('Delete Room','Delete this empty room and its beds?',parent=self): return
        ok,msg=self.db.delete_room(room_id)
        if not ok: messagebox.showwarning('Cannot Delete',msg,parent=self)
        self.show_rooms()

    def show_fees(self):
        self.page_key='fees'; self.clear_content('Fees Management')
        total=float(self.db.scalar('SELECT COALESCE(SUM(amount),0) FROM fees') or 0)
        paid=float(self.db.scalar('SELECT COALESCE(SUM(COALESCE(paid_amount,0)),0) FROM fees') or 0)
        outstanding=max(total-paid,0)
        records=int(self.db.scalar('SELECT COUNT(*) FROM fees') or 0)

        hero=ctk.CTkFrame(self.content,fg_color=COLORS['panel'],border_width=1,border_color=COLORS['border'],corner_radius=18)
        hero.pack(fill='x',pady=(0,14))
        hleft=ctk.CTkFrame(hero,fg_color='transparent'); hleft.pack(side='left',fill='x',expand=True,padx=22,pady=18)
        ctk.CTkLabel(hleft,text='Fee Management',font=ctk.CTkFont(size=25,weight='bold')).pack(anchor='w')
        ctk.CTkLabel(hleft,text='Track billing, payments and outstanding balances in one place.',text_color=COLORS['muted']).pack(anchor='w',pady=(3,0))
        hright=ctk.CTkFrame(hero,fg_color='transparent'); hright.pack(side='right',padx=18,pady=18)
        ctk.CTkButton(hright,text='＋  Add Fee Record',width=165,height=42,fg_color=COLORS['green'],hover_color='#13A982',command=self.add_fee_dialog).pack(side='left',padx=4)
        ctk.CTkButton(hright,text='Excel',width=85,height=42,fg_color=COLORS['blue'],command=self.export_fees_excel).pack(side='left',padx=4)
        ctk.CTkButton(hright,text='PDF',width=75,height=42,fg_color=COLORS['purple'],command=self.export_fees_pdf).pack(side='left',padx=4)

        cards=ctk.CTkFrame(self.content,fg_color='transparent'); cards.pack(fill='x',pady=(0,14))
        for i in range(4): cards.grid_columnconfigure(i,weight=1)
        self.stat_card(cards,'Total Billed',f'Rs. {total:,.0f}','All fee records',COLORS['blue']).grid(row=0,column=0,padx=4,sticky='ew')
        self.stat_card(cards,'Total Paid',f'Rs. {paid:,.0f}','Received payments',COLORS['green']).grid(row=0,column=1,padx=4,sticky='ew')
        self.stat_card(cards,'Outstanding',f'Rs. {outstanding:,.0f}','Balance remaining',COLORS['red']).grid(row=0,column=2,padx=4,sticky='ew')
        self.stat_card(cards,'Fee Records',records,'Total entries',COLORS['purple']).grid(row=0,column=3,padx=4,sticky='ew')

        panel=ctk.CTkFrame(self.content,fg_color=COLORS['panel'],border_width=1,border_color=COLORS['border'],corner_radius=16)
        panel.pack(fill='x',pady=(0,8))
        head=ctk.CTkFrame(panel,fg_color='transparent'); head.pack(fill='x',padx=16,pady=(12,8))
        ctk.CTkLabel(head,text='Fee Records',font=ctk.CTkFont(size=18,weight='bold')).pack(side='left')
        ctk.CTkLabel(head,text='Latest 8 records • PDF/Excel contains complete data',text_color=COLORS['muted']).pack(side='right')

        cols=('Resident','Fee Type','Month','Amount','Paid','Balance','Status','Due Date')
        table=ttk.Treeview(panel,columns=cols,show='headings',height=8)
        widths={'Resident':185,'Fee Type':125,'Month':125,'Amount':105,'Paid':105,'Balance':105,'Status':95,'Due Date':105}
        for c in cols:
            table.heading(c,text=c)
            table.column(c,width=widths[c],anchor='w' if c in ('Resident','Fee Type','Month','Status') else 'center',stretch=False)
        style=ttk.Style(); style.theme_use('clam')
        style.configure('Fee.Treeview',background=COLORS['panel2'],fieldbackground=COLORS['panel2'],foreground=COLORS['text'],rowheight=36,font=('Segoe UI',10),borderwidth=0)
        style.configure('Fee.Treeview.Heading',background=COLORS['border'],foreground=COLORS['text'],font=('Segoe UI',10,'bold'),relief='flat')
        style.map('Fee.Treeview',background=[('selected',COLORS['blue'])],foreground=[('selected','#FFFFFF')])
        table.configure(style='Fee.Treeview'); table.pack(fill='x',padx=12,pady=(0,10))
        rows=self.db.query("SELECT f.id,r.name,f.fee_type,f.billing_month,f.amount,COALESCE(f.paid_amount,0) paid_amount,MAX(f.amount-COALESCE(f.paid_amount,0),0) balance,f.payment_status,f.due_date FROM fees f JOIN residents r ON r.id=f.resident_id ORDER BY f.id DESC LIMIT 8")
        for r in rows:
            table.insert('', 'end', values=(r['name'],r['fee_type'],r['billing_month'] or '-',f"Rs. {float(r['amount'] or 0):,.0f}",f"Rs. {float(r['paid_amount'] or 0):,.0f}",f"Rs. {float(r['balance'] or 0):,.0f}",r['payment_status'],r['due_date'] or '-'))
        if not rows:
            ctk.CTkLabel(panel,text='No fee records yet. Click “＋ Add Fee Record” to create the first entry.',text_color=COLORS['muted']).pack(pady=(4,18))
        elif records>8:
            ctk.CTkLabel(panel,text=f'+ {records-8} more records are available in the Excel/PDF reports.',text_color=COLORS['muted']).pack(pady=(0,14))
        table.bind('<Double-1>', lambda e: self.edit_fee_dialog(table))
        ctk.CTkButton(head,text='Edit Selected',width=115,height=34,fg_color=COLORS['panel2'],command=lambda: self.edit_fee_dialog(table)).pack(side='right',padx=(8,0))

    def _fee_report_rows(self):
        rows=self.db.query("""SELECT f.id,r.resident_id,r.name,r.phone,f.fee_type,f.billing_month,
            f.amount,COALESCE(f.paid_amount,0) paid_amount,
            MAX(f.amount-COALESCE(f.paid_amount,0),0) outstanding,
            f.payment_status,f.due_date,f.payment_date,f.notes
            FROM fees f JOIN residents r ON r.id=f.resident_id ORDER BY f.id DESC""")
        return rows

    def export_fees_excel(self):
        rows=self._fee_report_rows()
        if not rows:
            messagebox.showwarning('No Fee Data','There are no fee records to export.',parent=self); return
        path=filedialog.asksaveasfilename(title='Export Fees to Excel',defaultextension='.xlsx',
            filetypes=[('Excel Workbook','*.xlsx')],initialfile=f'Hostel_Fee_Report_{datetime.now():%Y%m%d}.xlsx')
        if not path: return
        try:
            data=[]
            for r in rows:
                data.append({'Resident ID':r['resident_id'],'Resident Name':r['name'],'Phone':r['phone'] or '',
                    'Fee Type':r['fee_type'],'Billing Month':r['billing_month'] or '',
                    'Amount (Rs.)':float(r['amount'] or 0),'Paid (Rs.)':float(r['paid_amount'] or 0),
                    'Outstanding (Rs.)':float(r['outstanding'] or 0),'Status':r['payment_status'] or '',
                    'Due Date':r['due_date'] or '','Payment Date':r['payment_date'] or '','Notes':r['notes'] or ''})
            df=pd.DataFrame(data)
            summary=pd.DataFrame([{'Report':'Hostel Fee Report','Generated':datetime.now().strftime('%Y-%m-%d %H:%M'),
                'Total Billed (Rs.)':df['Amount (Rs.)'].sum(),'Total Paid (Rs.)':df['Paid (Rs.)'].sum(),
                'Total Outstanding (Rs.)':df['Outstanding (Rs.)'].sum(),'Records':len(df)}])
            with pd.ExcelWriter(path,engine='openpyxl') as writer:
                summary.to_excel(writer,index=False,sheet_name='Summary')
                df.to_excel(writer,index=False,sheet_name='Fee Details')
                ws=writer.book['Fee Details']
                for col in ws.columns:
                    letter=col[0].column_letter
                    max_len=max(len(str(c.value or '')) for c in col)
                    ws.column_dimensions[letter].width=min(max(max_len+2,12),32)
                for col in ('F','G','H'):
                    for cell in ws[col][1:]: cell.number_format='#,##0.00'
            messagebox.showinfo('Export Complete',f'Fee report exported successfully.\n\n{path}',parent=self)
        except Exception as e:
            messagebox.showerror('Excel Export Failed',str(e),parent=self)

    def export_fees_pdf(self):
        rows=self._fee_report_rows()
        if not rows:
            messagebox.showwarning('No Fee Data','There are no fee records to export.',parent=self); return
        path=filedialog.asksaveasfilename(title='Export Fees to PDF',defaultextension='.pdf',
            filetypes=[('PDF Document','*.pdf')],initialfile=f'Hostel_Fee_Report_{datetime.now():%Y%m%d}.pdf')
        if not path: return
        try:
            total=sum(float(r['amount'] or 0) for r in rows)
            paid=sum(float(r['paid_amount'] or 0) for r in rows)
            outstanding=sum(float(r['outstanding'] or 0) for r in rows)
            doc=SimpleDocTemplate(path,pagesize=landscape(A4),rightMargin=24,leftMargin=24,topMargin=24,bottomMargin=24)
            styles=getSampleStyleSheet()
            title=ParagraphStyle('ReportTitle',parent=styles['Title'],alignment=TA_CENTER,fontSize=20,spaceAfter=8)
            story=[Paragraph('HOSTEL MANAGEMENT SYSTEM — FEE REPORT',title),
                Paragraph(f'Generated: {datetime.now():%Y-%m-%d %H:%M}',styles['Normal']),Spacer(1,10)]
            summary_data=[['Total Billed','Total Paid','Outstanding','Fee Records'],
                [f'Rs. {total:,.2f}',f'Rs. {paid:,.2f}',f'Rs. {outstanding:,.2f}',str(len(rows))]]
            st=Table(summary_data,colWidths=[170,170,170,120])
            st.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),pdf_colors.HexColor('#173E80')),('TEXTCOLOR',(0,0),(-1,0),pdf_colors.white),('ALIGN',(0,0),(-1,-1),'CENTER'),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTNAME',(0,1),(-1,1),'Helvetica-Bold'),('GRID',(0,0),(-1,-1),0.5,pdf_colors.grey),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
            story += [st,Spacer(1,14)]
            data=[['Resident ID','Resident Name','Fee Type','Billing Month','Amount','Paid','Outstanding','Status','Due Date','Payment Date']]
            for r in rows:
                data.append([str(r['resident_id'] or ''),str(r['name'] or '')[:24],str(r['fee_type'] or '')[:18],str(r['billing_month'] or ''),
                    f"Rs. {float(r['amount'] or 0):,.0f}",f"Rs. {float(r['paid_amount'] or 0):,.0f}",f"Rs. {float(r['outstanding'] or 0):,.0f}",
                    str(r['payment_status'] or ''),str(r['due_date'] or ''),str(r['payment_date'] or '')])
            table=Table(data,colWidths=[70,105,85,78,70,70,78,60,72,78],repeatRows=1)
            table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),pdf_colors.HexColor('#0E1D31')),('TEXTCOLOR',(0,0),(-1,0),pdf_colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),7),('GRID',(0,0),(-1,-1),0.35,pdf_colors.grey),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
            story += [table,Spacer(1,10),Paragraph('Generated from the local Hostel Management System database.',styles['Normal'])]
            doc.build(story)
            messagebox.showinfo('Export Complete',f'PDF fee report exported successfully.\n\n{path}',parent=self)
        except Exception as e:
            messagebox.showerror('PDF Export Failed',str(e),parent=self)

    def add_fee_dialog(self):
        residents=self.db.query('SELECT id,name,resident_id FROM residents ORDER BY name')
        if not residents:
            messagebox.showwarning('No Residents','Add a resident before creating a fee.',parent=self); return
        win=ctk.CTkToplevel(self); win.title('Add Fee Record'); win.geometry('620x650'); win.resizable(False,False); win.transient(self); win.grab_set(); win.configure(fg_color=COLORS['bg'])
        ctk.CTkLabel(win,text='Add Fee Record',font=ctk.CTkFont(size=23,weight='bold')).pack(pady=(20,4))
        ctk.CTkLabel(win,text='Enter the fee details and click Save Fee Record.',text_color=COLORS['muted']).pack(pady=(0,14))
        f=ctk.CTkFrame(win,fg_color=COLORS['panel'],corner_radius=16); f.pack(fill='both',expand=True,padx=22,pady=(0,12))
        for i in range(2): f.grid_columnconfigure(i,weight=1)
        choices=[f"{r['resident_id']} — {r['name']}" for r in residents]; rmap={choices[i]:residents[i]['id'] for i in range(len(residents))}
        rv=tk.StringVar(value=choices[0])
        ctk.CTkLabel(f,text='Resident').grid(row=0,column=0,columnspan=2,sticky='w',padx=18,pady=(16,3))
        ctk.CTkComboBox(f,variable=rv,values=choices,height=38).grid(row=1,column=0,columnspan=2,sticky='ew',padx=18,pady=(0,10))
        def entry(row,col,label,placeholder=''):
            ctk.CTkLabel(f,text=label).grid(row=row,column=col,sticky='w',padx=18,pady=(4,3))
            e=ctk.CTkEntry(f,height=38,placeholder_text=placeholder); e.grid(row=row+1,column=col,sticky='ew',padx=18,pady=(0,8)); return e
        ft=entry(2,0,'Fee Type','Hostel / Tuition / Mess'); amt=entry(2,1,'Amount (Rs.)','e.g. 25000')
        ctk.CTkLabel(f,text='Due Date').grid(row=4,column=0,sticky='w',padx=18,pady=(4,3))
        due=DateEntry(f,selectmode='day',date_pattern='yyyy-mm-dd',background=COLORS['blue'],foreground='white',borderwidth=0); due.grid(row=5,column=0,sticky='ew',padx=18,pady=(0,8))
        ctk.CTkLabel(f,text='Billing Month').grid(row=4,column=1,sticky='w',padx=18,pady=(4,3))
        month=ctk.CTkComboBox(f,values=['January','February','March','April','May','June','July','August','September','October','November','December'],height=38)
        month.set(datetime.now().strftime('%B'))
        month.grid(row=5,column=1,sticky='ew',padx=18,pady=(0,8))
        ctk.CTkLabel(f,text='Payment Status').grid(row=6,column=0,sticky='w',padx=18,pady=(4,3))
        st=ctk.CTkComboBox(f,values=['Unpaid','Partial','Paid'],height=38); st.set('Unpaid'); st.grid(row=7,column=0,sticky='ew',padx=18,pady=(0,8))
        pa=entry(6,1,'Paid Amount (Rs.)','0')
        ctk.CTkLabel(f,text='Payment Date (optional)').grid(row=8,column=0,sticky='w',padx=18,pady=(4,3))
        pd=DateEntry(f,selectmode='day',date_pattern='yyyy-mm-dd',background=COLORS['blue'],foreground='white',borderwidth=0); pd.grid(row=9,column=0,sticky='ew',padx=18,pady=(0,8)); pd.delete(0,'end')
        ctk.CTkLabel(f,text='Notes').grid(row=8,column=1,sticky='w',padx=18,pady=(4,3))
        notes=ctk.CTkEntry(f,height=38,placeholder_text='Optional note'); notes.grid(row=9,column=1,sticky='ew',padx=18,pady=(0,8))
        def save():
            try: a=float(amt.get().replace(',','').strip()); pamt=float(pa.get().replace(',','').strip() or 0)
            except Exception: messagebox.showwarning('Invalid Amount','Amount and paid amount must be numeric.',parent=win); return
            if a<=0 or pamt<0 or pamt>a: messagebox.showwarning('Invalid Amount','Paid amount must be between 0 and total amount.',parent=win); return
            if not ft.get().strip(): messagebox.showwarning('Required','Fee type is required.',parent=win); return
            status='Paid' if pamt>=a else ('Partial' if pamt>0 else 'Unpaid')
            try:
                self.db.add_fee(rmap[rv.get()],ft.get().strip(),a,due.get().strip(),status,pamt,pd.get().strip(),month.get().strip(),notes.get().strip())
                win.destroy(); self.show_fees(); messagebox.showinfo('Fee Added','Fee record added successfully.',parent=self)
            except Exception as e: messagebox.showerror('Save Failed',str(e),parent=win)
        buttons=ctk.CTkFrame(win,fg_color='transparent'); buttons.pack(fill='x',padx=22,pady=(0,14))
        ctk.CTkButton(buttons,text='Cancel',height=44,fg_color=COLORS['panel2'],command=win.destroy).pack(side='left',fill='x',expand=True,padx=(0,6))
        ctk.CTkButton(buttons,text='✓  Save Fee Record',height=44,fg_color=COLORS['green'],hover_color='#13A982',command=save).pack(side='left',fill='x',expand=True,padx=(6,0))


    def edit_fee_dialog(self, table=None, fee_id=None):
        if fee_id is None and table is not None:
            sel=table.selection()
            if not sel:
                messagebox.showinfo('Select Fee','Please select a fee record first, then click Edit Selected.',parent=self); return
            vals=table.item(sel[0]).get('values', [])
            fee_rows=self.db.query("SELECT f.id,r.name,f.fee_type,f.billing_month,f.amount,COALESCE(f.paid_amount,0) paid_amount FROM fees f JOIN residents r ON r.id=f.resident_id ORDER BY f.id DESC LIMIT 8")
            for rr in fee_rows:
                key=(rr['name'],rr['fee_type'],rr['billing_month'] or '-',f"Rs. {float(rr['amount'] or 0):,.0f}",f"Rs. {float(rr['paid_amount'] or 0):,.0f}")
                if key == tuple(vals[:5]): fee_id=rr['id']; break
            if fee_id is None:
                messagebox.showerror('Edit Failed','Could not identify the selected fee record.',parent=self); return
        row=self.db.query('SELECT f.*,r.name resident_name,r.resident_id FROM fees f JOIN residents r ON r.id=f.resident_id WHERE f.id=?',(fee_id,))
        if not row:
            messagebox.showerror('Edit Failed','Fee record not found.',parent=self); return
        fee=row[0]; residents=self.db.query('SELECT id,name,resident_id FROM residents ORDER BY name')
        win=ctk.CTkToplevel(self); win.title('Edit Fee Record'); win.geometry('620x650'); win.resizable(False,False); win.transient(self); win.grab_set(); win.configure(fg_color=COLORS['bg'])
        ctk.CTkLabel(win,text='Edit Fee Record',font=ctk.CTkFont(size=23,weight='bold')).pack(pady=(20,4))
        ctk.CTkLabel(win,text='Update the fee details and save your changes.',text_color=COLORS['muted']).pack(pady=(0,14))
        f=ctk.CTkFrame(win,fg_color=COLORS['panel'],corner_radius=16); f.pack(fill='both',expand=True,padx=22,pady=(0,12))
        for i in range(2): f.grid_columnconfigure(i,weight=1)
        choices=[f"{r['resident_id']} — {r['name']}" for r in residents]; rmap={choices[i]:residents[i]['id'] for i in range(len(residents))}
        current=f"{fee['resident_id']} — {fee['resident_name']}"; rv=tk.StringVar(value=current if current in choices else choices[0])
        ctk.CTkLabel(f,text='Resident').grid(row=0,column=0,columnspan=2,sticky='w',padx=18,pady=(16,3)); ctk.CTkComboBox(f,variable=rv,values=choices,height=38).grid(row=1,column=0,columnspan=2,sticky='ew',padx=18,pady=(0,10))
        def entry(row,col,label,value='',placeholder=''):
            ctk.CTkLabel(f,text=label).grid(row=row,column=col,sticky='w',padx=18,pady=(4,3)); e=ctk.CTkEntry(f,height=38,placeholder_text=placeholder); e.insert(0,str(value or '')); e.grid(row=row+1,column=col,sticky='ew',padx=18,pady=(0,8)); return e
        ft=entry(2,0,'Fee Type',fee['fee_type'],'Hostel / Tuition / Mess'); amt=entry(2,1,'Amount (Rs.)',fee['amount'],'e.g. 25000')
        ctk.CTkLabel(f,text='Due Date').grid(row=4,column=0,sticky='w',padx=18,pady=(4,3)); due=DateEntry(f,selectmode='day',date_pattern='yyyy-mm-dd',background=COLORS['blue'],foreground='white',borderwidth=0); due.grid(row=5,column=0,sticky='ew',padx=18,pady=(0,8))
        try: due.set_date(fee['due_date'] or datetime.now().date())
        except Exception: pass
        ctk.CTkLabel(f,text='Billing Month').grid(row=4,column=1,sticky='w',padx=18,pady=(4,3))
        months=['January','February','March','April','May','June','July','August','September','October','November','December']
        current_month=str(fee['billing_month'] or '')
        month_values=months + ([current_month] if current_month and current_month not in months else [])
        month=ctk.CTkComboBox(f,values=month_values,height=38)
        month.set(current_month or datetime.now().strftime('%B'))
        month.grid(row=5,column=1,sticky='ew',padx=18,pady=(0,8))
        ctk.CTkLabel(f,text='Payment Status').grid(row=6,column=0,sticky='w',padx=18,pady=(4,3)); st=ctk.CTkComboBox(f,values=['Unpaid','Partial','Paid'],height=38); st.set(fee['payment_status'] or 'Unpaid'); st.grid(row=7,column=0,sticky='ew',padx=18,pady=(0,8))
        pa=entry(6,1,'Paid Amount (Rs.)',fee['paid_amount'] or 0,'0')
        ctk.CTkLabel(f,text='Payment Date (optional)').grid(row=8,column=0,sticky='w',padx=18,pady=(4,3)); pd=DateEntry(f,selectmode='day',date_pattern='yyyy-mm-dd',background=COLORS['blue'],foreground='white',borderwidth=0); pd.grid(row=9,column=0,sticky='ew',padx=18,pady=(0,8))
        if fee['payment_date']:
            try: pd.set_date(fee['payment_date'])
            except Exception: pass
        ctk.CTkLabel(f,text='Notes').grid(row=8,column=1,sticky='w',padx=18,pady=(4,3)); notes=ctk.CTkEntry(f,height=38,placeholder_text='Optional note'); notes.insert(0,fee['notes'] or ''); notes.grid(row=9,column=1,sticky='ew',padx=18,pady=(0,8))
        def save_edit():
            try: a=float(amt.get().replace(',','').strip()); pamt=float(pa.get().replace(',','').strip() or 0)
            except Exception: messagebox.showwarning('Invalid Amount','Amount and paid amount must be numeric.',parent=win); return
            if a<=0 or pamt<0 or pamt>a: messagebox.showwarning('Invalid Amount','Paid amount must be between 0 and total amount.',parent=win); return
            if not ft.get().strip(): messagebox.showwarning('Required','Fee type is required.',parent=win); return
            status='Paid' if pamt>=a else ('Partial' if pamt>0 else 'Unpaid')
            try:
                self.db.execute("UPDATE fees SET resident_id=?,fee_type=?,amount=?,due_date=?,payment_status=?,paid_amount=?,payment_date=?,billing_month=?,notes=? WHERE id=?",(rmap[rv.get()],ft.get().strip(),a,due.get().strip(),status,pamt,pd.get().strip(),month.get().strip(),notes.get().strip(),fee_id)); win.destroy(); self.show_fees(); messagebox.showinfo('Updated','Fee record updated successfully.',parent=self)
            except Exception as e: messagebox.showerror('Update Failed',str(e),parent=win)
        buttons=ctk.CTkFrame(win,fg_color='transparent'); buttons.pack(fill='x',padx=22,pady=(0,14)); ctk.CTkButton(buttons,text='Cancel',height=44,fg_color=COLORS['panel2'],command=win.destroy).pack(side='left',fill='x',expand=True,padx=(0,6)); ctk.CTkButton(buttons,text='✓  Save Changes',height=44,fg_color=COLORS['blue'],command=save_edit).pack(side='left',fill='x',expand=True,padx=(6,0))

    def show_reports(self):
        self.page_key='reports'; self.clear_content('Reports & Exports')
        ctk.CTkLabel(self.content,text='Reports & Exports',font=ctk.CTkFont(size=25,weight='bold')).pack(anchor='w')
        ctk.CTkLabel(self.content,text='Generate professional PDF/Excel reports from the current local database.',text_color=COLORS['muted']).pack(anchor='w',pady=(3,18))
        grid=ctk.CTkFrame(self.content,fg_color='transparent'); grid.pack(fill='x')
        cards=[
            ('Residents Report','Complete resident list with IDs, contact details, room/bed, status and photo availability.',COLORS['purple'],self.export_residents_pdf),
            ('Fees PDF Report','All fee records with billed, paid, outstanding, status and due/payment dates.',COLORS['green'],self.export_fees_pdf),
            ('Fees Excel Report','Detailed fee data plus a summary sheet for Excel analysis.',COLORS['blue'],self.export_fees_excel),
        ]
        for title,desc,color,cmd in cards:
            card=ctk.CTkFrame(grid,fg_color=COLORS['panel'],border_width=1,border_color=COLORS['border'],corner_radius=16)
            card.pack(fill='x',pady=7)
            ctk.CTkLabel(card,text=title,font=ctk.CTkFont(size=18,weight='bold')).pack(anchor='w',padx=20,pady=(16,4))
            ctk.CTkLabel(card,text=desc,text_color=COLORS['muted'],wraplength=900,justify='left').pack(anchor='w',padx=20,pady=(0,12))
            ctk.CTkButton(card,text='Generate',width=130,height=40,fg_color=color,command=cmd).pack(anchor='e',padx=20,pady=(0,16))

    def backup_folder(self):
        """Return a safe user-data backup folder outside the application folder."""
        documents = os.path.join(os.path.expanduser('~'), 'Documents')
        folder = os.path.join(documents, 'HostelManagement_Backups')
        os.makedirs(folder, exist_ok=True)
        return folder

    def create_backup(self, silent=False):
        """Create a complete ZIP backup of the SQLite database and resident photos."""
        try:
            self.db.conn.commit()
            folder = self.backup_folder()
            # Keep ONE backup file and overwrite it on every backup.
            backup_path = os.path.join(folder, 'HostelManagement_Backup.zip')

            # SQLite's online backup API makes a consistent copy while the app is running.
            temp_db = os.path.join(folder, f'.hostel_backup_{uuid.uuid4().hex}.db')
            source_conn = sqlite3.connect(DB_PATH)
            target_conn = sqlite3.connect(temp_db)
            try:
                source_conn.backup(target_conn)
            finally:
                target_conn.close()
                source_conn.close()

            with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.write(temp_db, arcname='hostel_management.db')
                photos_dir = os.path.join(BASE_DIR, 'resident_photos')
                if os.path.isdir(photos_dir):
                    for root, _dirs, files in os.walk(photos_dir):
                        for name in files:
                            full = os.path.join(root, name)
                            arcname = os.path.relpath(full, BASE_DIR)
                            zf.write(full, arcname=arcname)
            try:
                os.remove(temp_db)
            except OSError:
                pass

            if hasattr(self, 'backup_status_label'):
                self.backup_status_label.configure(
                    text=f'Last backup: {datetime.now():%d %b %Y, %I:%M %p}',
                    text_color=COLORS['green']
                )
            if not silent:
                messagebox.showinfo(
                    'Backup Complete',
                    f'Your complete hostel backup was created successfully.\n\n{backup_path}',
                    parent=self
                )
            return backup_path
        except Exception as e:
            if not silent:
                messagebox.showerror('Backup Failed', str(e), parent=self)
            return None

    def list_backup_files(self):
        # We keep a single rolling backup file.
        folder = self.backup_folder()
        backup_path = os.path.join(folder, 'HostelManagement_Backup.zip')
        return [backup_path] if os.path.isfile(backup_path) else []

    def auto_backup_on_start(self):
        """Make one automatic backup per calendar day."""
        try:
            folder = self.backup_folder()
            backup_path = os.path.join(folder, 'HostelManagement_Backup.zip')
            if not os.path.isfile(backup_path):
                self.create_backup(silent=True)
            else:
                modified = datetime.fromtimestamp(os.path.getmtime(backup_path)).date()
                if modified != datetime.now().date():
                    self.create_backup(silent=True)
        except Exception:
            # Automatic backup must never prevent the application from opening.
            pass

    def restore_backup(self, backup_path):
        if not backup_path or not os.path.isfile(backup_path):
            return

        if not messagebox.askyesno(
            'Restore Backup',
            'Restore this backup?\n\nCurrent database data will be replaced by the selected backup.',
            parent=self
        ):
            return

        try:
            with zipfile.ZipFile(backup_path, 'r') as zf:
                names = zf.namelist()
                if 'hostel_management.db' not in names:
                    raise ValueError('This backup does not contain a valid hostel_management.db file.')

                # Extract to a temporary location first.
                temp_dir = os.path.join(self.backup_folder(), f'.restore_{uuid.uuid4().hex}')
                os.makedirs(temp_dir, exist_ok=True)
                try:
                    db_member = zf.getinfo('hostel_management.db')
                    db_temp = os.path.join(temp_dir, 'hostel_management.db')
                    with zf.open(db_member) as src, open(db_temp, 'wb') as dst:
                        shutil.copyfileobj(src, dst)

                    # Close the live connection before replacing the database file.
                    self.db.close()
                    shutil.copy2(db_temp, DB_PATH)

                    # Restore resident photos. Remove old local photos first so the
                    # restored state exactly matches the backup.
                    photo_members = [n for n in names if n.startswith('resident_photos/') and not n.endswith('/')]
                    photos_dir = os.path.join(BASE_DIR, 'resident_photos')
                    if os.path.isdir(photos_dir):
                        shutil.rmtree(photos_dir, ignore_errors=True)
                    os.makedirs(photos_dir, exist_ok=True)
                    for member in photo_members:
                        target = os.path.join(BASE_DIR, member)
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        with zf.open(member) as src, open(target, 'wb') as dst:
                            shutil.copyfileobj(src, dst)

                    # Re-open the restored database.
                    self.db = DB(DB_PATH)
                finally:
                    shutil.rmtree(temp_dir, ignore_errors=True)

            messagebox.showinfo(
                'Restore Complete',
                'Backup restored successfully.\n\nThe dashboard will now refresh.',
                parent=self
            )
            self.show_dashboard()
        except Exception as e:
            try:
                if getattr(self, 'db', None):
                    self.db.close()
                self.db = DB(DB_PATH)
            except Exception:
                pass
            messagebox.showerror('Restore Failed', str(e), parent=self)

    def show_backup(self):
        self.page_key = 'backup'
        self.clear_content('Backup & Restore')

        hero = ctk.CTkFrame(
            self.content, fg_color=COLORS['panel'],
            border_width=1, border_color=COLORS['border'], corner_radius=18
        )
        hero.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(
            hero, text='Protect Your Hostel Data',
            font=ctk.CTkFont(size=25, weight='bold')
        ).pack(anchor='w', padx=24, pady=(20, 4))
        ctk.CTkLabel(
            hero,
            text='Create safe offline backups of your database and resident photos. Backups are stored separately from the live application data.',
            text_color=COLORS['muted'], wraplength=1000, justify='left'
        ).pack(anchor='w', padx=24, pady=(0, 18))

        cards = ctk.CTkFrame(self.content, fg_color='transparent')
        cards.pack(fill='x', pady=(0, 14))
        for i in range(3):
            cards.grid_columnconfigure(i, weight=1)

        total = len(self.list_backup_files())
        self.stat_card(cards, 'Backup Files', total, 'Stored on this computer', COLORS['blue']).grid(
            row=0, column=0, padx=5, sticky='ew'
        )
        self.stat_card(cards, 'Automatic', 'DAILY', 'One backup per day on app start', COLORS['green']).grid(
            row=0, column=1, padx=5, sticky='ew'
        )
        self.stat_card(cards, 'Retention', '20', 'Latest backups are kept', COLORS['orange']).grid(
            row=0, column=2, padx=5, sticky='ew'
        )

        actions = ctk.CTkFrame(
            self.content, fg_color=COLORS['panel'],
            border_width=1, border_color=COLORS['border'], corner_radius=16
        )
        actions.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(
            actions, text='Backup Actions',
            font=ctk.CTkFont(size=18, weight='bold')
        ).pack(anchor='w', padx=20, pady=(18, 12))

        btns = ctk.CTkFrame(actions, fg_color='transparent')
        btns.pack(fill='x', padx=20, pady=(0, 8))
        ctk.CTkButton(
            btns, text='💾  Backup Now', height=46, width=180,
            fg_color=COLORS['blue'], command=self.create_backup
        ).pack(side='left', padx=(0, 8))
        ctk.CTkButton(
            btns, text='📂  Open Backup Folder', height=46, width=190,
            fg_color=COLORS['panel2'], hover_color=COLORS['border'],
            command=lambda: self.open_backup_folder()
        ).pack(side='left', padx=8)

        self.backup_status_label = ctk.CTkLabel(
            actions, text='Backups include SQLite data + resident photos.',
            text_color=COLORS['muted']
        )
        self.backup_status_label.pack(anchor='w', padx=20, pady=(0, 18))

        box = ctk.CTkFrame(
            self.content, fg_color=COLORS['panel'],
            border_width=1, border_color=COLORS['border'], corner_radius=16
        )
        box.pack(fill='both', expand=True)
        ctk.CTkLabel(
            box, text='Backup History',
            font=ctk.CTkFont(size=18, weight='bold')
        ).pack(anchor='w', padx=20, pady=(18, 10))

        tree_frame = ctk.CTkFrame(box, fg_color='transparent')
        tree_frame.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        tree = ttk.Treeview(tree_frame, columns=('file', 'date', 'size'), show='headings', height=10)
        tree.heading('file', text='Backup File')
        tree.heading('date', text='Created')
        tree.heading('size', text='Size')
        tree.column('file', width=430, anchor='w')
        tree.column('date', width=190, anchor='w')
        tree.column('size', width=110, anchor='e')
        tree.pack(fill='both', expand=True)

        def load_backups():
            tree.delete(*tree.get_children())
            for path in self.list_backup_files():
                size_mb = os.path.getsize(path) / (1024 * 1024)
                created = datetime.fromtimestamp(os.path.getmtime(path)).strftime('%d %b %Y, %I:%M %p')
                tree.insert('', 'end', iid=path, values=(os.path.basename(path), created, f'{size_mb:.2f} MB'))

        def restore_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning('Select Backup', 'Please select a backup first.', parent=self)
                return
            self.restore_backup(sel[0])

        footer = ctk.CTkFrame(box, fg_color='transparent')
        footer.pack(fill='x', padx=16, pady=(0, 16))
        ctk.CTkButton(
            footer, text='♻  Restore Selected', width=170, height=40,
            fg_color=COLORS['orange'], hover_color='#D88900',
            command=restore_selected
        ).pack(side='left')
        ctk.CTkButton(
            footer, text='↻  Refresh', width=110, height=40,
            fg_color=COLORS['panel2'], hover_color=COLORS['border'],
            command=load_backups
        ).pack(side='right')
        ctk.CTkLabel(
            footer, text='Folder: Documents / HostelManagement_Backups',
            text_color=COLORS['muted']
        ).pack(side='right', padx=12)

        tree.bind('<Double-1>', lambda _e: restore_selected())
        load_backups()

    def open_backup_folder(self):
        folder = self.backup_folder()
        try:
            if os.name == 'nt':
                os.startfile(folder)
            elif os.name == 'darwin':
                os.system(f'open "{folder}"')
            else:
                os.system(f'xdg-open "{folder}"')
        except Exception as e:
            messagebox.showerror('Open Folder Failed', str(e), parent=self)

    def show_id_cards(self):
        self.page_key = 'idcards'
        self.clear_content('ID Cards')
        self._card_image = None
        self._card_photo = None

        toolbar = ctk.CTkFrame(self.content, fg_color='transparent')
        toolbar.pack(fill='x', pady=(0, 12))
        search = ctk.CTkEntry(toolbar, placeholder_text='Search name, ID, phone, CNIC...', height=42)
        search.pack(side='left', fill='x', expand=True, padx=(0, 8))
        ctk.CTkButton(toolbar, text='↻ Refresh', width=100, height=42, command=lambda: load_rows()).pack(side='right', padx=4)

        body = ctk.CTkFrame(self.content, fg_color='transparent')
        body.pack(fill='both', expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=14)
        left.grid(row=0, column=0, sticky='nsew', padx=(0, 14))
        columns = ('id', 'name', 'type', 'room', 'status')
        tree = ttk.Treeview(left, columns=columns, show='headings', height=20)
        for c, h, w in [('id', 'Resident ID', 130), ('name', 'Name', 160), ('type', 'Type', 75),
                        ('room', 'Room / Bed', 110), ('status', 'Status', 75)]:
            tree.heading(c, text=h)
            tree.column(c, width=w, anchor='w')
        tree.pack(fill='both', expand=True, padx=14, pady=14)

        right = ctk.CTkFrame(body, fg_color=COLORS['panel'], border_width=1, border_color=COLORS['border'], corner_radius=14, width=600)
        right.grid(row=0, column=1, sticky='n')
        ctk.CTkLabel(right, text='CARD PREVIEW', text_color=COLORS['muted'],
                     font=ctk.CTkFont(size=11, weight='bold')).pack(anchor='w', padx=18, pady=(16, 8))
        preview_holder = ctk.CTkFrame(right, width=560, height=347, fg_color=COLORS['panel2'], corner_radius=10)
        preview_holder.pack(padx=18, pady=(0, 12))
        preview_holder.pack_propagate(False)
        preview = tk.Label(preview_holder, text='Select a resident\nto see the ID card', bg=COLORS['panel2'],
                           fg=COLORS['muted'], font=('Segoe UI', 11), bd=0, highlightthickness=0)
        preview.pack(fill='both', expand=True)
        btn_row = ctk.CTkFrame(right, fg_color='transparent')
        btn_row.pack(fill='x', padx=18, pady=(0, 18))
        ctk.CTkButton(btn_row, text='⇩ Download Card (PNG)', height=42, fg_color=COLORS['green'],
                      hover_color='#12A57F', command=lambda: download_selected()).pack(side='left', fill='x', expand=True, padx=(0, 6))
        ctk.CTkButton(btn_row, text='⇩ Download All Cards', height=42, fg_color=COLORS['purple'],
                      command=lambda: download_all()).pack(side='left', fill='x', expand=True, padx=(6, 0))

        def build_card(db_id):
            r = self.db.conn.execute('SELECT * FROM residents WHERE id=?', (db_id,)).fetchone()
            if not r:
                return None, None
            return r, render_card(self.db.conn, r, self.db.resident_assignment(db_id))

        def selected_id():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning('Select Resident', 'Please select a resident first.', parent=self)
                return None
            return int(sel[0])

        def on_select(_event=None):
            sel = tree.selection()
            if not sel:
                return
            try:
                r, img = build_card(int(sel[0]))
                if img is None:
                    return
                from PIL import Image as PILImage, ImageTk
                self._card_image = img
                small = img.resize((560, 347), PILImage.LANCZOS)
                self._card_photo = ImageTk.PhotoImage(small, master=preview)  # keep a reference
                preview.configure(image=self._card_photo, text='')
                preview.image = self._card_photo
            except Exception as e:
                messagebox.showerror('Card Error', str(e), parent=self)

        def download_selected():
            db_id = selected_id()
            if not db_id:
                return
            try:
                r, img = build_card(db_id)
                path = filedialog.asksaveasfilename(
                    title='Save ID Card', defaultextension='.png', filetypes=[('PNG Image', '*.png')],
                    initialfile=f"hostel_card_{r['resident_id']}.png", parent=self)
                if not path:
                    return
                img.save(path, format='PNG')
                messagebox.showinfo('Card Saved', f'ID card saved successfully.\n\n{path}', parent=self)
            except Exception as e:
                messagebox.showerror('Download Failed', str(e), parent=self)

        def download_all():
            items = tree.get_children()
            if not items:
                messagebox.showwarning('No Residents', 'There are no residents to create cards for.', parent=self)
                return
            folder = filedialog.askdirectory(title='Select folder to save all ID cards', parent=self)
            if not folder:
                return
            saved, failed = 0, 0
            for iid in items:
                try:
                    r, img = build_card(int(iid))
                    img.save(os.path.join(folder, f"hostel_card_{r['resident_id']}.png"), format='PNG')
                    saved += 1
                except Exception:
                    failed += 1
            messagebox.showinfo('Done', f'{saved} card(s) saved to:\n{folder}' + (f'\n{failed} failed.' if failed else ''), parent=self)

        def load_rows(*_):
            term = search.get().strip()
            tree.delete(*tree.get_children())
            sql = '''SELECT r.id,r.resident_id,r.name,r.resident_type,r.status,
                     CASE WHEN hb.block_code IS NOT NULL THEN hb.block_code || ' / ' || rm.room_number || ' / Bed ' || b.bed_number ELSE '-' END AS room_label
                     FROM residents r
                     LEFT JOIN room_assignments ra ON ra.resident_id=r.id AND ra.status='Active'
                     LEFT JOIN beds b ON b.id=ra.bed_id
                     LEFT JOIN rooms rm ON rm.id=b.room_id
                     LEFT JOIN hostel_blocks hb ON hb.id=rm.block_id'''
            params = []
            if term:
                sql += " WHERE r.resident_id LIKE ? OR r.name LIKE ? OR r.phone LIKE ? OR r.cnic LIKE ? OR r.email LIKE ?"
                params = [f'%{term}%'] * 5
            sql += ' ORDER BY r.id DESC'
            for r in self.db.query(sql, params):
                tree.insert('', 'end', iid=str(r['id']), values=(r['resident_id'], r['name'], r['resident_type'], r['room_label'], r['status'] or 'Active'))

        search.bind('<KeyRelease>', load_rows)
        tree.bind('<<TreeviewSelect>>', on_select)
        tree.bind('<Double-1>', lambda _e: download_selected())
        load_rows()

    def show_complaints(self):
        self.page_key='complaints'; self.clear_content('Complaints')
        rows=self.db.query('''SELECT c.title,c.category,c.priority,c.status,r.name FROM complaints c JOIN residents r ON r.id=c.resident_id ORDER BY c.id DESC''')
        for r in rows:
            card=ctk.CTkFrame(self.content,fg_color=COLORS['panel'],border_width=1,border_color=COLORS['border'],corner_radius=12); card.pack(fill='x',pady=4)
            ctk.CTkLabel(card,text=r['title'],font=ctk.CTkFont(size=14,weight='bold')).pack(side='left',padx=16,pady=14)
            ctk.CTkLabel(card,text=f"{r['name']} • {r['category']}",text_color=COLORS['muted']).pack(side='left',padx=10)
            ctk.CTkLabel(card,text=r['priority'],text_color=COLORS['orange']).pack(side='right',padx=10)
            ctk.CTkLabel(card,text=r['status'],text_color=COLORS['green'] if r['status']=='Resolved' else COLORS['red']).pack(side='right',padx=10)
        if not rows: ctk.CTkLabel(self.content,text='No complaints found.',text_color=COLORS['muted']).pack(pady=50)

    def logout(self):
        if not messagebox.askyesno('Logout', 'Do you want to logout from the admin dashboard?', parent=self):
            return
        self.db.close()
        self.withdraw()
        if self.login_window is not None and self.login_window.winfo_exists():
            self.login_window.deiconify()
            self.login_window.password.delete(0, 'end')
            self.login_window.error_label.configure(text='')
            self.login_window.username.focus_set()
        self.destroy()

    def on_close(self):
        self.db.close(); self.destroy()


if __name__ == '__main__':
    login = LoginWindow(lambda: None)
    login.mainloop()
