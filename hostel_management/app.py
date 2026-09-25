from flask import Flask, render_template
from sqlalchemy import event
from config import config
from models import db, Resident, HostelBlock, Room, Bed, RoomAssignment, Fee, Complaint, CheckInOut
from routes import register_routes
import os
from datetime import datetime

def _enable_sqlite_foreign_keys(db_engine):
    """Enable SQLite foreign-key enforcement for every DB connection."""
    @event.listens_for(db_engine, 'connect')
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.close()


def create_app(config_name='development'):
    """Application factory"""
    app = Flask(__name__)
    
    # Load configuration
    app.config.from_object(config[config_name])
    
    # Create upload folder
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    # Initialize database
    db.init_app(app)
    
    with app.app_context():
        _enable_sqlite_foreign_keys(db.engine)
        db.create_all()
        create_sample_data()
    
    # Register blueprints
    register_routes(app)
    
    # Error handlers
    @app.errorhandler(404)
    def not_found(error):
        return render_template('404.html'), 404
    
    @app.errorhandler(500)
    def server_error(error):
        return render_template('500.html'), 500
    
    # Context processor for template globals
    @app.context_processor
    def inject_globals():
        return {
            'now': datetime.utcnow(),
            'app_name': 'Hostel Management System'
        }
    
    return app

def create_sample_data():
    """Create sample data for testing"""
    
    # Check if data already exists
    if HostelBlock.query.first():
        return
    
    # Create blocks
    block_a = HostelBlock(
        block_name='Block A',
        block_code='A',
        total_rooms=20,
        total_capacity=80,
        warden='Mr. Ahmed Khan',
        contact='+92-300-1234567'
    )
    
    block_b = HostelBlock(
        block_name='Block B',
        block_code='B',
        total_rooms=20,
        total_capacity=80,
        warden='Mr. Hassan Ali',
        contact='+92-300-7654321'
    )
    
    db.session.add_all([block_a, block_b])
    db.session.flush()
    
    # Create rooms with beds
    for block in [block_a, block_b]:
        for floor in range(1, 3):
            for room_num in range(1, 6):
                room = Room(
                    block_id=block.id,
                    room_number=f'{block.block_code}-{floor}{room_num:02d}',
                    floor=floor,
                    room_type='Quad',
                    total_beds=4
                )
                db.session.add(room)
                db.session.flush()
                
                # Create beds
                for bed_num in range(1, 5):
                    bed = Bed(
                        room_id=room.id,
                        bed_number=f'B{bed_num}'
                    )
                    db.session.add(bed)
    
    # Create sample residents
    students = [
        Resident(
            name='Ali Khan',
            email='ali.khan@university.edu',
            phone='0300-1234567',
            cnic='12345-1234567-1',
            resident_type='Student',
            department='Computer Science',
            emergency_contact_name='Fatima Khan',
            emergency_contact_phone='0300-9999999',
            status='Active'
        ),
        Resident(
            name='Ayesha Ahmed',
            email='ayesha.ahmed@university.edu',
            phone='0300-2345678',
            cnic='12346-1234567-1',
            resident_type='Student',
            department='Software Engineering',
            emergency_contact_name='Hassan Ahmed',
            emergency_contact_phone='0300-8888888',
            status='Active'
        ),
        Resident(
            name='Muhammad Hassan',
            email='hassan.m@university.edu',
            phone='0300-3456789',
            cnic='12347-1234567-1',
            resident_type='Student',
            department='Business Administration',
            emergency_contact_name='Amna Hassan',
            emergency_contact_phone='0300-7777777',
            status='Active'
        ),
    ]
    
    employees = [
        Resident(
            name='Dr. Ahmed Abbas',
            email='a.abbas@university.edu',
            phone='0300-4567890',
            cnic='12348-1234567-1',
            resident_type='Employee',
            department='Faculty Housing',
            emergency_contact_name='Laila Abbas',
            emergency_contact_phone='0300-6666666',
            status='Active'
        ),
    ]
    
    # Generate IDs and add residents
    for resident in students + employees:
        resident.generate_ids()
        db.session.add(resident)
    
    db.session.flush()
    
    # Assign residents to rooms
    rooms = Room.query.all()[:4]
    beds = []
    for room in rooms:
        beds.extend(room.beds)
    
    for i, resident in enumerate(students + employees):
        if i < len(beds):
            bed = beds[i]
            assignment = RoomAssignment(
                resident_id=resident.id,
                bed_id=bed.id,
                status='Active'
            )
            
            bed.is_occupied = True
            bed.room.occupied_beds += 1
            
            db.session.add(assignment)
    
    # Create sample fees
    for resident in students:
        for month in range(1, 4):
            fee = Fee(
                resident_id=resident.id,
                fee_type='Monthly Hostel Fee',
                amount=3000,
                billing_month=datetime(2026, month, 1),
                payment_status='Paid' if month < 3 else 'Unpaid'
            )
            db.session.add(fee)
        
        mess_fee = Fee(
            resident_id=resident.id,
            fee_type='Mess Fee',
            amount=2000,
            billing_month=datetime(2026, 3, 1),
            payment_status='Unpaid'
        )
        db.session.add(mess_fee)
    
    # Create sample complaints
    complaint1 = Complaint(
        resident_id=students[0].id,
        title='AC not working in room',
        description='The air conditioner in room A-101 is making strange noises and not cooling properly',
        category='Maintenance',
        priority='High',
        status='Pending'
    )
    
    complaint2 = Complaint(
        resident_id=students[1].id,
        title='Water shortage',
        description='No water in the washroom during evening hours',
        category='Maintenance',
        priority='Urgent',
        status='In Progress'
    )
    
    db.session.add_all([complaint1, complaint2])
    
    # Create check-in records
    for resident in students[:2]:
        check_in = CheckInOut(
            resident_id=resident.id,
            check_in_date=datetime(2026, 1, 15),
            check_in_notes='Checked in successfully',
            is_checked_in=True
        )
        db.session.add(check_in)
    
    db.session.commit()
    print("✅ Sample data created successfully!")

if __name__ == '__main__':
    app = create_app('development')
    print("""
    
    ╔═══════════════════════════════════════════╗
    ║   HOSTEL MANAGEMENT SYSTEM                ║
    ║   Starting Server...                      ║
    ║   http://localhost:5000                   ║
    ╚═══════════════════════════════════════════╝
    """)
    app.run(debug=True, host='0.0.0.0', port=5000)
