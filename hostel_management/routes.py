from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, send_file
from models import (
    db, Resident, HostelBlock, Room, Bed, RoomAssignment, 
    Fee, Complaint, CheckInOut, DatabaseViews
)
from card_generator import HostelCardGenerator
from datetime import datetime, timedelta
from io import BytesIO
import os

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

# Create blueprints
residents_bp = Blueprint('residents', __name__, url_prefix='/residents')
rooms_bp = Blueprint('rooms', __name__, url_prefix='/rooms')
fees_bp = Blueprint('fees', __name__, url_prefix='/fees')
complaints_bp = Blueprint('complaints', __name__, url_prefix='/complaints')
dashboard_bp = Blueprint('dashboard', __name__, url_prefix='/dashboard')

# ==================== DASHBOARD ====================

@dashboard_bp.route('/')
def index():
    """Main dashboard"""
    total_residents = Resident.query.filter_by(status='Active').count()
    total_blocks = HostelBlock.query.count()
    total_rooms = Room.query.count()
    total_beds = db.session.query(db.func.sum(Room.total_beds)).scalar() or 0
    occupied_beds = db.session.query(db.func.sum(Room.occupied_beds)).scalar() or 0
    available_beds = total_beds - occupied_beds
    
    occupancy_rate = (occupied_beds / total_beds * 100) if total_beds > 0 else 0
    
    unpaid_fees_count = Fee.query.filter_by(payment_status='Unpaid').count()
    pending_complaints = Complaint.query.filter(
        Complaint.status.in_(['Pending', 'In Progress'])
    ).count()
    
    recent_residents = Resident.query.order_by(Resident.created_at.desc()).limit(5).all()
    recent_complaints = Complaint.query.order_by(Complaint.created_at.desc()).limit(5).all()
    
    return render_template('dashboard.html',
        total_residents=total_residents,
        total_blocks=total_blocks,
        total_rooms=total_rooms,
        total_beds=total_beds,
        occupied_beds=occupied_beds,
        available_beds=available_beds,
        occupancy_rate=round(occupancy_rate, 2),
        unpaid_fees_count=unpaid_fees_count,
        pending_complaints=pending_complaints,
        recent_residents=recent_residents,
        recent_complaints=recent_complaints
    )

# ==================== RESIDENTS ====================

@residents_bp.route('/')
def list_residents():
    """List all residents"""
    page = request.args.get('page', 1, type=int)
    resident_type = request.args.get('type', '')
    status = request.args.get('status', 'Active')
    
    query = Resident.query
    
    if resident_type:
        query = query.filter_by(resident_type=resident_type)
    if status:
        query = query.filter_by(status=status)
    
    residents = query.paginate(page=page, per_page=10)
    
    return render_template('residents/list.html', residents=residents)

@residents_bp.route('/add', methods=['GET', 'POST'])
def add_resident():
    """Add new resident"""
    if request.method == 'POST':
        try:
            resident = Resident(
                name=request.form.get('name'),
                email=request.form.get('email'),
                phone=request.form.get('phone'),
                cnic=request.form.get('cnic'),
                resident_type=request.form.get('resident_type'),
                department=request.form.get('department'),
                emergency_contact_name=request.form.get('emergency_contact_name'),
                emergency_contact_phone=request.form.get('emergency_contact_phone'),
            )
            
            resident.generate_ids()
            
            db.session.add(resident)
            db.session.commit()
            
            flash(f'Resident {resident.name} added successfully! ID: {resident.resident_id}', 'success')
            return redirect(url_for('residents.view_resident', resident_id=resident.id))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    return render_template('residents/add.html')


@residents_bp.route('/import', methods=['GET', 'POST'])
def import_residents():
    """Import residents from Excel/CSV with automatic field detection."""
    if request.method == 'POST':
        uploaded = request.files.get('file')

        if not uploaded or not uploaded.filename:
            flash('Please select an Excel (.xlsx/.xls) or CSV file.', 'error')
            return redirect(url_for('residents.import_residents'))

        filename = uploaded.filename.lower()
        if not filename.endswith(('.xlsx', '.xls', '.csv')):
            flash('Unsupported file type. Use .xlsx, .xls, or .csv.', 'error')
            return redirect(url_for('residents.import_residents'))

        try:
            if filename.endswith('.csv'):
                df = pd.read_csv(uploaded)
            else:
                df = pd.read_excel(uploaded)

            # Normalize headers so users can use common Excel naming variations.
            aliases = {
                'full name': 'name', 'resident name': 'name', 'student name': 'name',
                'email address': 'email', 'phone number': 'phone', 'mobile': 'phone',
                'mobile number': 'phone', 'cnic number': 'cnic', 'registration no': 'cnic',
                'registration number': 'cnic', 'type': 'resident_type',
                'resident type': 'resident_type', 'program': 'department',
                'department/program': 'department', 'emergency name': 'emergency_contact_name',
                'emergency phone': 'emergency_contact_phone', 'status': 'status',
                'joining date': 'joining_date', 'join date': 'joining_date',
                'block': 'block_code', 'block code': 'block_code',
                'room': 'room_number', 'room no': 'room_number', 'room number': 'room_number',
                'bed': 'bed_number', 'bed no': 'bed_number', 'bed number': 'bed_number'
            }

            normalized = {}
            for col in df.columns:
                key = str(col).strip().lower().replace('_', ' ')
                normalized[col] = aliases.get(key, key.replace(' ', '_'))
            df.rename(columns=normalized, inplace=True)

            required = ['name', 'phone', 'resident_type']
            missing = [c for c in required if c not in df.columns]
            if missing:
                flash('Missing required Excel columns: ' + ', '.join(missing), 'error')
                return redirect(url_for('residents.import_residents'))

            # Clean NaN values.
            df = df.where(pd.notna(df), None)

            allowed_types = {'student': 'Student', 'employee': 'Employee', 'worker': 'Worker'}
            allowed_status = {'active': 'Active', 'inactive': 'Inactive', 'suspended': 'Suspended'}

            created = 0
            skipped = 0
            errors = []
            assignment_warnings = []

            for excel_row, row in df.iterrows():
                row_no = excel_row + 2
                try:
                    with db.session.begin_nested():
                        name = str(row.get('name') or '').strip()
                        phone = str(row.get('phone') or '').strip()
                        raw_type = str(row.get('resident_type') or '').strip()
                        resident_type = allowed_types.get(raw_type.lower(), raw_type.title())

                        if not name or not phone:
                            raise ValueError('Name and phone are required.')
                        if resident_type not in {'Student', 'Employee', 'Worker'}:
                            raise ValueError('Resident Type must be Student, Employee, or Worker.')

                        email = str(row.get('email') or '').strip() or None
                        cnic = str(row.get('cnic') or '').strip() or None

                        # Duplicate protection: existing unique values are skipped.
                        if email and Resident.query.filter_by(email=email).first():
                            skipped += 1
                            continue
                        if cnic and Resident.query.filter_by(cnic=cnic).first():
                            skipped += 1
                            continue

                        resident = Resident(
                            name=name[:100],
                            email=email[:120] if email else None,
                            phone=phone[:15],
                            cnic=cnic[:15] if cnic else None,
                            resident_type=resident_type,
                            department=(str(row.get('department') or '').strip()[:100] or None),
                            emergency_contact_name=(str(row.get('emergency_contact_name') or '').strip()[:100] or None),
                            emergency_contact_phone=(str(row.get('emergency_contact_phone') or '').strip()[:15] or None),
                            status=allowed_status.get(str(row.get('status') or 'Active').strip().lower(), 'Active')
                        )

                        raw_date = row.get('joining_date')
                        if raw_date:
                            try:
                                resident.joining_date = pd.to_datetime(raw_date).to_pydatetime()
                            except Exception:
                                raise ValueError('Invalid Joining Date.')

                        resident.generate_ids()
                        db.session.add(resident)
                        db.session.flush()

                        # Optional room/bed assignment from Excel.
                        block_code = str(row.get('block_code') or '').strip()
                        room_number = str(row.get('room_number') or '').strip()
                        bed_number = str(row.get('bed_number') or '').strip()

                        if room_number and bed_number:
                            room_query = Room.query.filter_by(room_number=room_number)
                            if block_code:
                                block = HostelBlock.query.filter_by(block_code=block_code).first()
                                if block:
                                    room_query = room_query.filter_by(block_id=block.id)
                                else:
                                    assignment_warnings.append(
                                        f'Row {row_no}: Block "{block_code}" not found; resident imported without assignment.'
                                    )
                                    room_query = None

                            room = room_query.first() if room_query is not None else None
                            if room:
                                bed = Bed.query.filter_by(room_id=room.id, bed_number=bed_number).first()
                                if bed and not bed.is_occupied:
                                    assignment = RoomAssignment(
                                        resident_id=resident.id,
                                        bed_id=bed.id,
                                        assignment_date=datetime.utcnow(),
                                        status='Active'
                                    )
                                    db.session.add(assignment)
                                    bed.is_occupied = True
                                    room.occupied_beds = sum(1 for b in room.beds if b.is_occupied)
                                else:
                                    assignment_warnings.append(
                                        f'Row {row_no}: Bed "{bed_number}" unavailable in room "{room_number}".'
                                    )
                            else:
                                assignment_warnings.append(
                                    f'Row {row_no}: Room "{room_number}" not found; resident imported without assignment.'
                                )

                        created += 1
                except Exception as row_error:
                    errors.append(f'Row {row_no}: {str(row_error)}')

            if errors:
                # Rows successfully flushed before an error are committed below;
                # row-level rollback above keeps failed rows isolated.
                pass

            db.session.commit()

            message = f'Import completed: {created} resident(s) added'
            if skipped:
                message += f', {skipped} duplicate row(s) skipped'
            if errors:
                message += f', {len(errors)} row(s) failed'
            flash(message + '.', 'success' if created else 'info')

            if errors:
                for error in errors[:10]:
                    flash(error, 'error')
            if assignment_warnings:
                flash(f'{len(assignment_warnings)} room/bed assignment warning(s). Check imported residents.', 'info')

            return redirect(url_for('residents.list_residents'))

        except Exception as e:
            db.session.rollback()
            flash(f'Import failed: {str(e)}', 'error')
            return redirect(url_for('residents.import_residents'))

    return render_template('residents/import.html')


@residents_bp.route('/import/template')
def download_import_template():
    """Download a ready-to-fill Excel import template."""
    columns = [
        'name', 'email', 'phone', 'cnic', 'resident_type', 'department',
        'emergency_contact_name', 'emergency_contact_phone', 'status',
        'joining_date', 'block_code', 'room_number', 'bed_number'
    ]
    sample = pd.DataFrame([
        {
            'name': 'Ali Raza',
            'email': 'ali@example.com',
            'phone': '03001234567',
            'cnic': '35202-1234567-1',
            'resident_type': 'Student',
            'department': 'Artificial Intelligence',
            'emergency_contact_name': 'Ahmed Raza',
            'emergency_contact_phone': '03009876543',
            'status': 'Active',
            'joining_date': '2026-09-26',
            'block_code': 'A',
            'room_number': '101',
            'bed_number': 'B1'
        }
    ], columns=columns)

    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        sample.to_excel(writer, index=False, sheet_name='Residents')
        ws = writer.book['Residents']
        for column_cells in ws.columns:
            max_length = max(len(str(cell.value or '')) for cell in column_cells) + 2
            ws.column_dimensions[column_cells[0].column_letter].width = min(max_length, 30)

    output.seek(0)
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='hostel_residents_import_template.xlsx'
    )

@residents_bp.route('/<int:resident_id>')
def view_resident(resident_id):
    """View resident details"""
    resident = Resident.query.get_or_404(resident_id)
    assignment = resident.get_active_assignment()
    
    # Generate hostel card
    card_gen = HostelCardGenerator()
    card_bytes = card_gen.get_card_bytes(resident, assignment)
    card_base64 = __import__('base64').b64encode(card_bytes.getvalue()).decode()
    
    return render_template('residents/view.html', 
        resident=resident, 
        assignment=assignment,
        card_image=card_base64
    )

@residents_bp.route('/<int:resident_id>/edit', methods=['GET', 'POST'])
def edit_resident(resident_id):
    """Edit resident"""
    resident = Resident.query.get_or_404(resident_id)
    
    if request.method == 'POST':
        try:
            resident.name = request.form.get('name')
            resident.email = request.form.get('email')
            resident.phone = request.form.get('phone')
            resident.cnic = request.form.get('cnic')
            resident.resident_type = request.form.get('resident_type')
            resident.department = request.form.get('department')
            resident.emergency_contact_name = request.form.get('emergency_contact_name')
            resident.emergency_contact_phone = request.form.get('emergency_contact_phone')
            resident.status = request.form.get('status')
            
            db.session.commit()
            flash('Resident updated successfully!', 'success')
            return redirect(url_for('residents.view_resident', resident_id=resident.id))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    return render_template('residents/edit.html', resident=resident)

@residents_bp.route('/<int:resident_id>/card')
def download_card(resident_id):
    """Download resident hostel ID card as a PNG image."""
    resident = Resident.query.get_or_404(resident_id)
    assignment = resident.get_active_assignment()

    card_gen = HostelCardGenerator()
    card_bytes = card_gen.get_card_bytes(resident, assignment)

    return send_file(
        card_bytes,
        mimetype='image/png',
        as_attachment=True,
        download_name=f'hostel_card_{resident.resident_id}.png'
    )


@residents_bp.route('/<int:resident_id>/card/pdf')
def download_card_pdf(resident_id):
    """Download the resident ID card as a print-ready PDF."""
    resident = Resident.query.get_or_404(resident_id)
    assignment = resident.get_active_assignment()

    # Generate the same card image used by the resident preview/download.
    card_gen = HostelCardGenerator()
    card_bytes = card_gen.get_card_bytes(resident, assignment)

    # Keep the card at its original 850x540 aspect ratio and fit it
    # cleanly on a landscape A4 page with margins.
    pdf_buffer = BytesIO()
    page_width, page_height = landscape(A4)
    pdf = canvas.Canvas(pdf_buffer, pagesize=(page_width, page_height))

    margin = 28
    available_width = page_width - (2 * margin)
    available_height = page_height - (2 * margin)
    card_ratio = 850 / 540

    draw_width = available_width
    draw_height = draw_width / card_ratio
    if draw_height > available_height:
        draw_height = available_height
        draw_width = draw_height * card_ratio

    x = (page_width - draw_width) / 2
    y = (page_height - draw_height) / 2

    pdf.drawImage(
        ImageReader(card_bytes),
        x, y,
        width=draw_width,
        height=draw_height,
        preserveAspectRatio=True,
        mask='auto'
    )
    pdf.showPage()
    pdf.save()
    pdf_buffer.seek(0)

    return send_file(
        pdf_buffer,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'hostel_card_{resident.resident_id}.pdf'
    )

# ==================== ROOMS ====================

@rooms_bp.route('/')
def list_rooms():
    """List all rooms"""
    block_id = request.args.get('block', '')
    
    blocks = HostelBlock.query.all()
    
    if block_id:
        rooms = Room.query.filter_by(block_id=block_id).all()
    else:
        rooms = Room.query.all()
    
    return render_template('rooms/list.html', rooms=rooms, blocks=blocks)

@rooms_bp.route('/add-block', methods=['GET', 'POST'])
def add_block():
    """Add hostel block"""
    if request.method == 'POST':
        try:
            block = HostelBlock(
                block_name=request.form.get('block_name'),
                block_code=request.form.get('block_code'),
                total_rooms=request.form.get('total_rooms', type=int),
                warden=request.form.get('warden'),
                contact=request.form.get('contact'),
            )
            
            db.session.add(block)
            db.session.commit()
            
            flash(f'Block {block.block_name} added successfully!', 'success')
            return redirect(url_for('rooms.list_rooms'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    return render_template('rooms/add_block.html')

@rooms_bp.route('/add-room', methods=['GET', 'POST'])
def add_room():
    """Add room"""
    if request.method == 'POST':
        try:
            block_id = request.form.get('block_id', type=int)
            room_number = request.form.get('room_number')
            floor = request.form.get('floor', type=int)
            room_type = request.form.get('room_type')
            total_beds = request.form.get('total_beds', type=int)
            
            room = Room(
                block_id=block_id,
                room_number=room_number,
                floor=floor,
                room_type=room_type,
                total_beds=total_beds,
            )
            
            db.session.add(room)
            db.session.flush()
            
            # Create beds
            for i in range(total_beds):
                bed = Bed(
                    room_id=room.id,
                    bed_number=f'B{i+1}'
                )
                db.session.add(bed)
            
            db.session.commit()
            flash(f'Room {room_number} with {total_beds} beds added!', 'success')
            return redirect(url_for('rooms.list_rooms'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    blocks = HostelBlock.query.all()
    return render_template('rooms/add_room.html', blocks=blocks)

@rooms_bp.route('/<int:room_id>/assign', methods=['GET', 'POST'])
def assign_resident(room_id):
    """Assign resident to room"""
    room = Room.query.get_or_404(room_id)
    
    if request.method == 'POST':
        try:
            resident_id = request.form.get('resident_id', type=int)
            bed_id = request.form.get('bed_id', type=int)
            expected_checkout = request.form.get('expected_checkout_date')
            
            # Check if resident already has active assignment
            existing = RoomAssignment.query.join(Resident).filter(
                Resident.id == resident_id,
                RoomAssignment.status == 'Active'
            ).first()
            
            if existing:
                flash(f'Resident already has active room assignment!', 'error')
            else:
                bed = Bed.query.filter_by(id=bed_id, room_id=room.id).first()
                if not bed:
                    raise ValueError('Selected bed does not belong to this room.')
                if bed.is_occupied or bed.assignment:
                    raise ValueError('Selected bed is already occupied.')

                assignment = RoomAssignment(
                    resident_id=resident_id,
                    bed_id=bed.id,
                    expected_checkout_date=datetime.strptime(expected_checkout, '%Y-%m-%d') if expected_checkout else None
                )

                # Keep denormalized occupancy counter synchronized with the assignment.
                bed.is_occupied = True
                room.occupied_beds = Bed.query.filter_by(room_id=room.id, is_occupied=True).count()

                db.session.add(assignment)
                db.session.commit()
                
                flash('Resident assigned successfully!', 'success')
                return redirect(url_for('rooms.list_rooms'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    unassigned_residents = Resident.query.filter(
        ~Resident.room_assignment.has()
    ).all()
    available_beds = room.get_available_bed()
    
    return render_template('rooms/assign_resident.html', 
        room=room, 
        residents=unassigned_residents,
        available_beds=room.beds
    )

# ==================== FEES ====================

@fees_bp.route('/')
def list_fees():
    """List all fees"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    
    query = Fee.query
    if status:
        query = query.filter_by(payment_status=status)
    
    fees = query.paginate(page=page, per_page=15)
    return render_template('fees/list.html', fees=fees)

@fees_bp.route('/add', methods=['GET', 'POST'])
def add_fee():
    """Add fee"""
    if request.method == 'POST':
        try:
            resident_id = request.form.get('resident_id', type=int)
            fee_type = request.form.get('fee_type')
            amount = request.form.get('amount', type=float)
            billing_month = request.form.get('billing_month')
            
            fee = Fee(
                resident_id=resident_id,
                fee_type=fee_type,
                amount=amount,
                billing_month=datetime.strptime(billing_month, '%Y-%m') if billing_month else datetime.utcnow(),
                payment_status='Unpaid'
            )
            
            db.session.add(fee)
            db.session.commit()
            
            flash('Fee added successfully!', 'success')
            return redirect(url_for('fees.list_fees'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    residents = Resident.query.filter_by(status='Active').all()
    return render_template('fees/add.html', residents=residents)

@fees_bp.route('/<int:fee_id>/mark-paid', methods=['POST'])
def mark_paid(fee_id):
    """Mark fee as paid"""
    try:
        fee = Fee.query.get_or_404(fee_id)
        fee.payment_status = 'Paid'
        fee.payment_date = datetime.utcnow()
        fee.payment_method = request.form.get('payment_method', 'Cash')
        
        db.session.commit()
        flash('Fee marked as paid!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('fees.list_fees'))

# ==================== COMPLAINTS ====================

@complaints_bp.route('/')
def list_complaints():
    """List all complaints"""
    status = request.args.get('status', '')
    
    query = Complaint.query
    if status:
        query = query.filter_by(status=status)
    
    complaints = query.order_by(Complaint.created_at.desc()).all()
    return render_template('complaints/list.html', complaints=complaints)

@complaints_bp.route('/add', methods=['GET', 'POST'])
def add_complaint():
    """Add complaint"""
    if request.method == 'POST':
        try:
            resident_id = request.form.get('resident_id', type=int)
            title = request.form.get('title')
            description = request.form.get('description')
            category = request.form.get('category')
            priority = request.form.get('priority', 'Normal')
            
            complaint = Complaint(
                resident_id=resident_id,
                title=title,
                description=description,
                category=category,
                priority=priority,
                status='Pending'
            )
            
            db.session.add(complaint)
            db.session.commit()
            
            flash('Complaint submitted successfully!', 'success')
            return redirect(url_for('complaints.list_complaints'))
        
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'error')
    
    residents = Resident.query.filter_by(status='Active').all()
    return render_template('complaints/add.html', residents=residents)

@complaints_bp.route('/<int:complaint_id>/update', methods=['POST'])
def update_complaint(complaint_id):
    """Update complaint status"""
    try:
        complaint = Complaint.query.get_or_404(complaint_id)
        complaint.status = request.form.get('status')
        complaint.resolution_notes = request.form.get('resolution_notes')
        
        if complaint.status == 'Resolved':
            complaint.resolved_date = datetime.utcnow()
        
        db.session.commit()
        flash('Complaint updated!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('complaints.list_complaints'))

# ==================== API ENDPOINTS ====================

@dashboard_bp.route('/api/statistics')
def get_statistics():
    """Get statistics for dashboard"""
    return jsonify({
        'total_residents': Resident.query.filter_by(status='Active').count(),
        'available_beds': DatabaseViews.available_beds().__len__(),
        'pending_complaints': Complaint.query.filter(
            Complaint.status.in_(['Pending', 'In Progress'])
        ).count(),
        'unpaid_fees': Fee.query.filter_by(payment_status='Unpaid').count(),
        'occupancy_rate': round(DatabaseViews.occupancy_rate(), 2)
    })

def register_routes(app):
    """Register all blueprints"""
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(residents_bp)
    app.register_blueprint(rooms_bp)
    app.register_blueprint(fees_bp)
    app.register_blueprint(complaints_bp)
    from id_card_routes import id_cards_bp
    app.register_blueprint(id_cards_bp)
