from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import uuid
import qrcode
import io
from base64 import b64encode

db = SQLAlchemy()

class Resident(db.Model):
    """Resident/Student/Employee/Worker Model"""
    __tablename__ = 'residents'
    
    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.String(20), unique=True, nullable=False, index=True)
    card_id = db.Column(db.String(20), unique=True, nullable=False, index=True)
    
    # Personal Info
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True)
    phone = db.Column(db.String(15), nullable=False)
    cnic = db.Column(db.String(15), unique=True)
    
    # Resident Type
    resident_type = db.Column(db.String(20), nullable=False)  # Student, Employee, Worker
    department = db.Column(db.String(100))  # Program/Department
    
    # Photo
    profile_photo = db.Column(db.String(255))  # File path
    
    # Dates
    joining_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    
    # Emergency Contact
    emergency_contact_name = db.Column(db.String(100))
    emergency_contact_phone = db.Column(db.String(15))
    
    # Status
    status = db.Column(db.String(20), default='Active')  # Active, Inactive, Suspended
    
    # Relations
    room_assignment = db.relationship('RoomAssignment', backref='resident', uselist=False, cascade='all, delete-orphan')
    fees = db.relationship('Fee', backref='resident', cascade='all, delete-orphan')
    complaints = db.relationship('Complaint', backref='resident', cascade='all, delete-orphan')
    check_ins = db.relationship('CheckInOut', backref='resident', cascade='all, delete-orphan')
    id_card = db.relationship(
        'ResidentCard',
        back_populates='resident',
        uselist=False,
        cascade='all, delete-orphan'
    )
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Resident {self.resident_id} - {self.name}>'
    
    def generate_ids(self):
        """Generate Resident ID and Card ID"""
        if not self.resident_id:
            year = datetime.utcnow().year
            count = Resident.query.filter_by(resident_type=self.resident_type).count() + 1
            type_prefix = self.resident_type[0:2].upper()  # ST, EM, WO
            self.resident_id = f"HR-{year}-{type_prefix}{count:05d}"
        
        if not self.card_id:
            self.card_id = str(uuid.uuid4())[:12].upper()
    
    def get_active_assignment(self):
        """Get current active room assignment"""
        return RoomAssignment.query.filter_by(
            resident_id=self.id,
            status='Active'
        ).first()
    
    def get_total_dues(self):
        """Calculate total unpaid fees"""
        unpaid_fees = Fee.query.filter_by(
            resident_id=self.id,
            payment_status='Unpaid'
        ).all()
        return sum(fee.amount for fee in unpaid_fees)


class ResidentCard(db.Model):
    """Separate ID Card Model for a Resident."""

    __tablename__ = 'resident_cards'

    id = db.Column(db.Integer, primary_key=True)

    # One resident can have one card record.
    resident_id = db.Column(
        db.Integer,
        db.ForeignKey('residents.id'),
        nullable=False,
        unique=True,
        index=True
    )

    issue_date = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    expiry_date = db.Column(
        db.DateTime,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default='Active'
    )

    qr_data = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    resident = db.relationship(
        'Resident',
        back_populates='id_card'
    )

    def __repr__(self):
        return f'<ResidentCard {self.id} - Resident {self.resident_id}>'

    @classmethod
    def create_for_resident(cls, resident, validity_days=365):
        """Create a card record for a resident."""
        issue_date = datetime.utcnow()
        expiry_date = issue_date + timedelta(days=validity_days)

        qr_data = (
            f"HOSTEL-ID-CARD|"
            f"Card ID:{resident.card_id}|"
            f"Resident ID:{resident.resident_id}|"
            f"Name:{resident.name}"
        )

        return cls(
            resident_id=resident.id,
            issue_date=issue_date,
            expiry_date=expiry_date,
            status='Active',
            qr_data=qr_data
        )

    def refresh_qr_data(self):
        """Keep QR data synchronized with the current resident."""
        if not self.resident:
            return

        self.qr_data = (
            f"HOSTEL-ID-CARD|"
            f"Card ID:{self.resident.card_id}|"
            f"Resident ID:{self.resident.resident_id}|"
            f"Name:{self.resident.name}"
        )

    def is_expired(self):
        return datetime.utcnow() > self.expiry_date

    def is_active(self):
        return self.status == 'Active' and not self.is_expired()


class HostelBlock(db.Model):
    """Hostel Block Model"""
    __tablename__ = 'hostel_blocks'
    
    id = db.Column(db.Integer, primary_key=True)
    block_name = db.Column(db.String(50), unique=True, nullable=False)
    block_code = db.Column(db.String(10), unique=True)
    total_rooms = db.Column(db.Integer)
    total_capacity = db.Column(db.Integer)
    warden = db.Column(db.String(100))
    contact = db.Column(db.String(15))
    
    rooms = db.relationship('Room', backref='block', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<HostelBlock {self.block_name}>'


class Room(db.Model):
    """Room Model"""
    __tablename__ = 'rooms'
    
    id = db.Column(db.Integer, primary_key=True)
    block_id = db.Column(db.Integer, db.ForeignKey('hostel_blocks.id'), nullable=False)
    room_number = db.Column(db.String(20), nullable=False)
    floor = db.Column(db.Integer)
    room_type = db.Column(db.String(30))  # Single, Double, Triple, Quad
    total_beds = db.Column(db.Integer, default=4)
    occupied_beds = db.Column(db.Integer, default=0)
    
    beds = db.relationship('Bed', backref='room', cascade='all, delete-orphan')
    
    __table_args__ = (db.UniqueConstraint('block_id', 'room_number', name='uq_block_room'),)
    
    def __repr__(self):
        return f'<Room {self.block.block_name}-{self.room_number}>'
    
    @property
    def available_beds(self):
        return sum(1 for bed in self.beds if not bed.is_occupied)
    
    def get_available_bed(self):
        """Get first available bed"""
        return Bed.query.filter_by(room_id=self.id, is_occupied=False).first()


class Bed(db.Model):
    """Bed Model"""
    __tablename__ = 'beds'
    
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    bed_number = db.Column(db.String(10), nullable=False)
    is_occupied = db.Column(db.Boolean, default=False)
    assignment = db.relationship('RoomAssignment', back_populates='bed', uselist=False, cascade='all, delete-orphan')
    
    __table_args__ = (db.UniqueConstraint('room_id', 'bed_number', name='uq_room_bed'),)
    
    def __repr__(self):
        return f'<Bed {self.room.room_number}-{self.bed_number}>'


class RoomAssignment(db.Model):
    """Room Assignment Model"""
    __tablename__ = 'room_assignments'
    
    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.id'), nullable=False, unique=True)
    bed_id = db.Column(db.Integer, db.ForeignKey('beds.id'), nullable=False, unique=True)
    
    assignment_date = db.Column(db.DateTime, default=datetime.utcnow)
    expected_checkout_date = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='Active')  # Active, Inactive
    notes = db.Column(db.Text)
    
    bed = db.relationship('Bed', back_populates='assignment', uselist=False)
    
    def __repr__(self):
        return f'<RoomAssignment {self.resident.name} - {self.bed.room.block.block_name}>'


class Fee(db.Model):
    """Hostel Fees Model"""
    __tablename__ = 'fees'
    
    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.id'), nullable=False)
    
    # Fee Details
    fee_type = db.Column(db.String(50), nullable=False)  # Hostel Fee, Mess Fee, Security, Utilities
    amount = db.Column(db.Float, nullable=False)
    billing_month = db.Column(db.DateTime, nullable=False)
    
    # Payment Info
    payment_status = db.Column(db.String(20), default='Unpaid')  # Paid, Unpaid, Partial
    payment_date = db.Column(db.DateTime)
    payment_method = db.Column(db.String(50))  # Cash, Check, Transfer, Card
    
    # Admin Notes
    notes = db.Column(db.Text)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Fee {self.resident.name} - {self.fee_type}>'


class Complaint(db.Model):
    """Complaint/Maintenance Request Model"""
    __tablename__ = 'complaints'
    
    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.id'), nullable=False)
    
    # Complaint Details
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False)  # Maintenance, Cleanliness, Noise, Security, Other
    
    # Status Tracking
    status = db.Column(db.String(20), default='Pending')  # Pending, In Progress, Resolved, Closed
    priority = db.Column(db.String(20), default='Normal')  # Low, Normal, High, Urgent
    
    # Resolution
    resolution_notes = db.Column(db.Text)
    resolved_date = db.Column(db.DateTime)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Complaint {self.title} - {self.status}>'


class CheckInOut(db.Model):
    """Check-In/Check-Out Model"""
    __tablename__ = 'check_in_outs'
    
    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.Integer, db.ForeignKey('residents.id'), nullable=False)
    
    # Check-In
    check_in_date = db.Column(db.DateTime)
    check_in_notes = db.Column(db.Text)
    
    # Check-Out
    check_out_date = db.Column(db.DateTime)
    check_out_reason = db.Column(db.String(200))
    check_out_notes = db.Column(db.Text)
    
    # Current Status
    is_checked_in = db.Column(db.Boolean, default=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<CheckInOut {self.resident.name} - {"Checked In" if self.is_checked_in else "Checked Out"}>'


# Database Views (Queries)
class DatabaseViews:
    """Helper class for common database queries/views"""
    
    @staticmethod
    def current_residents():
        """Get all active residents"""
        return Resident.query.filter_by(status='Active').all()
    
    @staticmethod
    def available_beds():
        """Get all available beds"""
        return Bed.query.filter_by(is_occupied=False).all()
    
    @staticmethod
    def occupied_rooms():
        """Get all occupied rooms"""
        return Room.query.filter(Room.occupied_beds > 0).all()
    
    @staticmethod
    def unpaid_fees():
        """Get all unpaid fees"""
        return Fee.query.filter_by(payment_status='Unpaid').all()
    
    @staticmethod
    def student_residents():
        """Get all student residents"""
        return Resident.query.filter_by(resident_type='Student', status='Active').all()
    
    @staticmethod
    def employee_residents():
        """Get all employee residents"""
        return Resident.query.filter_by(resident_type='Employee', status='Active').all()
    
    @staticmethod
    def pending_complaints():
        """Get all pending complaints"""
        return Complaint.query.filter(Complaint.status.in_(['Pending', 'In Progress'])).all()
    
    @staticmethod
    def checked_in_residents():
        """Get all currently checked-in residents"""
        check_ins = CheckInOut.query.filter_by(is_checked_in=True).all()
        return [ci.resident for ci in check_ins]
    
    @staticmethod
    def occupancy_rate():
        """Get hostel occupancy rate"""
        total_beds = db.session.query(db.func.sum(Room.total_beds)).scalar() or 0
        occupied_beds = db.session.query(db.func.sum(Room.occupied_beds)).scalar() or 0
        if total_beds == 0:
            return 0
        return (occupied_beds / total_beds) * 100
