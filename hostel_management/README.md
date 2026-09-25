# 🏨 Hostel Resident Management System

Ek complete Python Flask project jo hostel ke residents, rooms, fees, aur complaints ko manage karne ke liye hai.

## ✨ Features

### 1. **Resident Management** 👥
- Residents (Student, Employee, Worker) add kro
- Auto-generated Resident ID (HR-YEAR-TYPE00001)
- Auto-generated Card ID
- Profile information store kro
- Emergency contact details
- Status tracking (Active, Inactive, Suspended)

### 2. **Room & Bed Management** 🛏️
- Hostel Blocks create kro
- Rooms add kro with capacity
- Beds automatically create hote hain
- Occupancy tracking
- Available beds view kro

### 3. **Hostel ID Card** 🎫
- Automatically generate professional hostel cards
- QR code generation for each resident
- Card PDF download option
- Card preview in system

### 4. **Room Assignment** 🔗
- Residents ko specific rooms & beds assign kro
- Multiple residents ko prevent kro same bed se
- Assignment date tracking
- Expected checkout date

### 5. **Fees Management** 💰
- Monthly hostel fees track kro
- Mess fees
- Security deposits
- Other charges
- Payment status (Paid/Unpaid)
- Payment tracking

### 6. **Complaints System** 🔧
- Maintenance requests submit kro
- Complaint categorization
- Priority levels (Low/Normal/High/Urgent)
- Status tracking (Pending/In Progress/Resolved/Closed)
- Resolution notes

### 7. **Check-In/Check-Out** 📋
- Resident check-in dates
- Check-out tracking
- Reason recording


### 9. **Excel/CSV Bulk Import** 📥
- Residents ko Excel/CSV se bulk import karo.
- Ready-made Excel template download karo.
- Required fields: `name`, `phone`, `resident_type`.
- Resident ID aur Card ID automatically generate hote hain.
- Duplicate email/CNIC rows automatically skip hoti hain.
- Optional `block_code`, `room_number`, `bed_number` columns se room/bed assignment bhi ho sakti hai.
- Import ke baad row-level errors aur assignment warnings show hoti hain.

### 8. **Database Views** 📊
- Current residents list
- Available beds view
- Occupied rooms
- Unpaid fees report
- Student residents filter
- Employee residents filter
- Pending complaints
- Checked-in residents

## 📦 Installation

### 1. Python install kro (3.8+)
```bash
python --version
```

### 2. Project folder create kro
```bash
mkdir hostel_management
cd hostel_management
```

### 3. Requirements install kro
```bash
pip install -r requirements.txt
```

### 4. Application start kro
```bash
python app.py
```

Browser mein open kro: **http://localhost:5000**

## 🗂️ Project Structure

```
hostel_management/
│
├── app.py                  # Main Flask application
├── config.py              # Configuration settings
├── models.py              # Database models
├── routes.py              # All routes/views
├── card_generator.py      # Hostel card & QR generation
│
├── templates/             # HTML templates
│   ├── base.html
│   ├── dashboard.html
│   ├── residents/
│   │   ├── list.html
│   │   ├── add.html
│   │   ├── edit.html
│   │   └── view.html
│   ├── rooms/
│   │   ├── list.html
│   │   ├── add_room.html
│   │   ├── add_block.html
│   │   └── assign_resident.html
│   ├── fees/
│   │   ├── list.html
│   │   └── add.html
│   ├── complaints/
│   │   ├── list.html
│   │   └── add.html
│   ├── 404.html
│   └── 500.html
│
├── uploads/               # Profile photos folder
├── requirements.txt       # Python dependencies
└── hostel_management.db   # SQLite database
```

## 🗄️ Database Schema

### **Residents Table**
```sql
CREATE TABLE residents (
    id              INTEGER PRIMARY KEY
    resident_id     VARCHAR(20) UNIQUE      -- HR-2026-ST00001
    card_id         VARCHAR(20) UNIQUE      
    name            VARCHAR(100)
    email           VARCHAR(120) UNIQUE
    phone           VARCHAR(15)
    cnic            VARCHAR(15) UNIQUE
    resident_type   VARCHAR(20)             -- Student, Employee, Worker
    department      VARCHAR(100)
    profile_photo   VARCHAR(255)
    joining_date    DATETIME
    emergency_contact_name VARCHAR(100)
    emergency_contact_phone VARCHAR(15)
    status          VARCHAR(20)             -- Active, Inactive, Suspended
    created_at      DATETIME
    updated_at      DATETIME
)
```

### **HostelBlock Table**
```sql
CREATE TABLE hostel_blocks (
    id              INTEGER PRIMARY KEY
    block_name      VARCHAR(50) UNIQUE      -- Block A, Block B
    block_code      VARCHAR(10) UNIQUE      -- A, B, C
    total_rooms     INTEGER
    total_capacity  INTEGER
    warden          VARCHAR(100)
    contact         VARCHAR(15)
)
```

### **Room Table**
```sql
CREATE TABLE rooms (
    id              INTEGER PRIMARY KEY
    block_id        INTEGER FOREIGN KEY
    room_number     VARCHAR(20)             -- A-204, B-305
    floor           INTEGER
    room_type       VARCHAR(30)             -- Single, Double, Triple, Quad
    total_beds      INTEGER
    occupied_beds   INTEGER
)
```

### **Bed Table**
```sql
CREATE TABLE beds (
    id              INTEGER PRIMARY KEY
    room_id         INTEGER FOREIGN KEY
    bed_number      VARCHAR(10)             -- B1, B2, B3, B4
    is_occupied     BOOLEAN DEFAULT FALSE
)
```

### **RoomAssignment Table**
```sql
CREATE TABLE room_assignments (
    id                      INTEGER PRIMARY KEY
    resident_id             INTEGER FOREIGN KEY UNIQUE
    bed_id                  INTEGER FOREIGN KEY UNIQUE
    assignment_date         DATETIME
    expected_checkout_date  DATETIME
    status                  VARCHAR(20)     -- Active, Inactive
    notes                   TEXT
)
```

### **Fee Table**
```sql
CREATE TABLE fees (
    id              INTEGER PRIMARY KEY
    resident_id     INTEGER FOREIGN KEY
    fee_type        VARCHAR(50)             -- Hostel Fee, Mess Fee, Security
    amount          FLOAT
    billing_month   DATETIME
    payment_status  VARCHAR(20)             -- Paid, Unpaid, Partial
    payment_date    DATETIME
    payment_method  VARCHAR(50)
    notes           TEXT
)
```

### **Complaint Table**
```sql
CREATE TABLE complaints (
    id              INTEGER PRIMARY KEY
    resident_id     INTEGER FOREIGN KEY
    title           VARCHAR(150)
    description     TEXT
    category        VARCHAR(50)             -- Maintenance, Cleanliness, Noise, Security
    status          VARCHAR(20)             -- Pending, In Progress, Resolved, Closed
    priority        VARCHAR(20)             -- Low, Normal, High, Urgent
    resolution_notes TEXT
    resolved_date   DATETIME
)
```

### **CheckInOut Table**
```sql
CREATE TABLE check_in_outs (
    id              INTEGER PRIMARY KEY
    resident_id     INTEGER FOREIGN KEY
    check_in_date   DATETIME
    check_in_notes  TEXT
    check_out_date  DATETIME
    check_out_reason VARCHAR(200)
    check_out_notes TEXT
    is_checked_in   BOOLEAN
)
```

## 🚀 How to Use

### 1. **Dashboard** 📊
Sabse pehle dashboard dekhna - sab statistics ek jaga par milengi:
- Total residents
- Available beds
- Occupancy rate
- Pending fees & complaints
- Recent activity

### 2. **Add Residents** 👥
```
Dashboard → Residents → Add Resident
```
- Name, email, phone enter kro
- Resident type select kro (Student/Employee/Worker)
- Department mention kro
- Emergency contact add kro
- **System automatically generate karega:**
  - Resident ID (e.g., HR-2026-ST00001)
  - Card ID

### 3. **Create Rooms & Beds** 🛏️
```
Dashboard → Rooms → Add Block (first)
          → Rooms → Add Room
```
- Block create kro (Block A, Block B)
- Rooms add kro
- System automatically create karega beds

### 4. **Assign Residents to Rooms** 🔗
```
Rooms → Assign button → Select resident & bed
```
- Available residents aur beds dikhenge
- Resident ko specific bed assign kro
- System automatically track karega occupancy

### 5. **Generate Hostel Cards** 🎫
```
Residents → View Resident → Download Card
```
- Professional hostel card PNG format mein download hoga
- Card mein QR code hoga
- Card print karane ke liye ready

### 6. **Track Fees** 💰
```
Dashboard → Fees → Add Fee
```
- Resident select kro
- Fee type select kro (Hostel Fee, Mess Fee, etc.)
- Amount aur month enter kro
- Payment status track kro
- Mark as Paid button se payment mark kro

### 7. **Manage Complaints** 🔧
```
Dashboard → Complaints → New Complaint
```
- Resident select kro
- Complaint title aur description enter kro
- Category select kro (Maintenance, Cleanliness, Noise, etc.)
- Priority set kro
- Status update kro (Pending → In Progress → Resolved)

### 8. **View Reports** 📋
```
Dashboard mein sab reports available hain:
- Current residents
- Available beds
- Unpaid fees
- Pending complaints
- Occupancy stats
```

## 🎯 Database Views (Pre-built Queries)

```python
# Current active residents
DatabaseViews.current_residents()

# Available beds
DatabaseViews.available_beds()

# Occupied rooms
DatabaseViews.occupied_rooms()

# Unpaid fees
DatabaseViews.unpaid_fees()

# Student residents only
DatabaseViews.student_residents()

# Employee residents only
DatabaseViews.employee_residents()

# Pending complaints
DatabaseViews.pending_complaints()

# Checked-in residents
DatabaseViews.checked_in_residents()

# Occupancy rate percentage
DatabaseViews.occupancy_rate()
```

## 🔑 Default Sample Data

System automatically create karta hai:
- **Block A & Block B** (20 rooms har ek)
- **20 Rooms** har block mein (4 beds har ek)
- **4 Sample Residents** (3 students, 1 employee)
- **Sample Fees** (paid aur unpaid)
- **Sample Complaints**

## 🎨 UI Features

- Beautiful gradient design
- Responsive layout (mobile friendly)
- Real-time statistics
- Color-coded status badges
- Occupancy progress bars
- Modal forms
- Pagination
- Filtering & sorting

## 🛡️ Security Features

- Input validation on all forms
- SQL injection prevention (SQLAlchemy ORM)
- CSRF protection (Flask-WTF)
- Unique constraints on critical fields
- Status-based access control (Active/Inactive)
- Logging of all operations

## 🔧 Troubleshooting

### Database error mein?
```bash
# Delete existing database
rm hostel_management.db

# Restart app - automatically recreate hoga
python app.py
```

### Port already in use?
```bash
# Change port in app.py
app.run(debug=True, host='0.0.0.0', port=5001)  # 5001 use kro
```

### CSS nahi load ho raha?
- Browser cache clear kro (Ctrl+Shift+Delete)
- Hard refresh kro (Ctrl+F5)

## 📧 API Endpoints

```
GET  /dashboard/                          # Main dashboard
GET  /dashboard/api/statistics            # JSON statistics

GET  /residents/                          # List residents
POST /residents/add                       # Add resident
GET  /residents/<id>                      # View resident
POST /residents/<id>/edit                 # Edit resident
GET  /residents/<id>/card                 # Download card

GET  /rooms/                              # List rooms
POST /rooms/add-block                     # Add block
POST /rooms/add-room                      # Add room
POST /rooms/<id>/assign                   # Assign resident

GET  /fees/                               # List fees
POST /fees/add                            # Add fee
POST /fees/<id>/mark-paid                 # Mark fee paid

GET  /complaints/                         # List complaints
POST /complaints/add                      # Add complaint
POST /complaints/<id>/update              # Update complaint
```

## 🎓 Learning Concepts

Yeh project sikhata hai:

1. **Flask** - Web framework
2. **SQLAlchemy** - ORM database
3. **Database Design** - Tables aur relationships
4. **HTML/CSS** - Frontend
5. **Forms & Validation** - User input
6. **QR Code Generation** - Pillow library
7. **File Upload** - Image handling
8. **Error Handling** - Exception management
9. **RESTful Design** - API endpoints
10. **Database Queries** - Complex select statements

## 📊 Sample Workflow

```
Step 1: Add Hostel Block (Block A)
        ↓
Step 2: Add Rooms to Block (A-101, A-102, etc.)
        ↓
Step 3: System creates Beds (B1, B2, B3, B4 in each room)
        ↓
Step 4: Add Residents (Students/Employees)
        ↓
Step 5: System generates Resident IDs & Card IDs
        ↓
Step 6: Assign Residents to Beds
        ↓
Step 7: System updates Occupancy
        ↓
Step 8: Add Fees for each resident
        ↓
Step 9: Track payment status
        ↓
Step 10: Submit complaints
         ↓
Step 11: Update complaint status
```

## 📝 Configuration

`config.py` mein change kar sakta hai:

```python
# Database
SQLALCHEMY_DATABASE_URI = 'sqlite:///hostel_management.db'

# Upload folder
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')

# Max file size
MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB
```

## 🚢 Deployment

Production mein use karne ke liye:

```python
# app.py mein
if __name__ == '__main__':
    app = create_app('production')  # development se change kro
    app.run(debug=False, host='0.0.0.0', port=8000)
```

## 📞 Support

Koi issue aaye to:
1. Browser console check kro (F12)
2. Server logs dekhno
3. Database backup rakho
4. Sample data recreate kro

## 📜 License

Free for educational purpose ✅

---

**Happy Hostel Managing! 🏨✨**


## Desktop V2 Resident Editing
The desktop application now supports editing/updating imported or manually added residents, double-click editing, deletion with room/bed release, and room/bed reassignment. See `UPDATE_V2_NOTES.txt`.
