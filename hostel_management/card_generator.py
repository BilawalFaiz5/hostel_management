import qrcode
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
from datetime import datetime, timedelta
import os

class HostelCardGenerator:
    """Generate hostel resident cards with QR codes"""
    
    # Card dimensions
    CARD_WIDTH = 850  # pixels (typical credit card)
    CARD_HEIGHT = 540
    BORDER = 30
    
    # Colors
    HEADER_BG = (0, 102, 204)  # Blue
    TEXT_COLOR = (0, 0, 0)
    SECONDARY_TEXT = (64, 64, 64)
    
    def __init__(self):
        self.font_large = None
        self.font_medium = None
        self.font_small = None
        self.load_fonts()
    
    def load_fonts(self):
        """Load fonts with fallback"""
        try:
            self.font_large = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
            self.font_medium = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
            self.font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
        except:
            # Fallback to default font
            self.font_large = ImageFont.load_default()
            self.font_medium = ImageFont.load_default()
            self.font_small = ImageFont.load_default()
    
    def generate_qr_code(self, data):
        """Generate QR code image"""
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=5,
            border=2,
        )
        qr.add_data(data)
        qr.make(fit=True)
        qr_image = qr.make_image(fill_color="black", back_color="white")
        return qr_image.resize((120, 120), Image.Resampling.LANCZOS)
    
    def generate_card(self, resident, assignment=None):
        """Generate hostel card image"""
        
        # Create card background
        card = Image.new('RGB', (self.CARD_WIDTH, self.CARD_HEIGHT), 'white')
        draw = ImageDraw.Draw(card)
        
        # Draw header
        draw.rectangle(
            [(0, 0), (self.CARD_WIDTH, 80)],
            fill=self.HEADER_BG
        )
        
        # Header text
        draw.text(
            (self.CARD_WIDTH // 2, 20),
            "UNIVERSITY HOSTEL",
            font=self.font_large,
            fill=(255, 255, 255),
            anchor="mm"
        )
        draw.text(
            (self.CARD_WIDTH // 2, 60),
            "RESIDENT ID CARD",
            font=self.font_small,
            fill=(255, 255, 255),
            anchor="mm"
        )
        
        # Profile photo placeholder
        photo_x, photo_y = 50, 120
        photo_size = 90
        draw.rectangle(
            [(photo_x, photo_y), (photo_x + photo_size, photo_y + photo_size)],
            outline=self.SECONDARY_TEXT,
            width=2
        )
        draw.text(
            (photo_x + photo_size // 2, photo_y + photo_size // 2),
            "[PHOTO]",
            font=self.font_small,
            fill=self.SECONDARY_TEXT,
            anchor="mm"
        )
        
        # Information section
        info_x = photo_x + photo_size + 30
        info_y = 120
        line_height = 28
        
        # Name
        draw.text(
            (info_x, info_y),
            f"Name: {resident.name}",
            font=self.font_medium,
            fill=self.TEXT_COLOR
        )
        
        # Resident ID
        draw.text(
            (info_x, info_y + line_height),
            f"ID: {resident.resident_id}",
            font=self.font_medium,
            fill=self.TEXT_COLOR
        )
        
        # Type
        draw.text(
            (info_x, info_y + 2 * line_height),
            f"Type: {resident.resident_type}",
            font=self.font_medium,
            fill=self.TEXT_COLOR
        )
        
        # Department
        dept_text = f"Dept: {resident.department or 'N/A'}"[:30]
        draw.text(
            (info_x, info_y + 3 * line_height),
            dept_text,
            font=self.font_medium,
            fill=self.TEXT_COLOR
        )
        
        # Room and Bed info
        room_info = "Room: -"
        bed_info = "Bed: -"
        
        if assignment:
            room = assignment.bed.room
            block = room.block
            room_info = f"Hostel: {block.block_name}, Room: {room.room_number}"
            bed_info = f"Bed: {assignment.bed.bed_number}"
        
        draw.text(
            (info_x, info_y + 4 * line_height),
            room_info,
            font=self.font_medium,
            fill=self.TEXT_COLOR
        )
        
        draw.text(
            (info_x, info_y + 5 * line_height),
            bed_info,
            font=self.font_small,
            fill=self.TEXT_COLOR
        )
        
        # Validity
        validity_date = (datetime.now() + timedelta(days=365)).strftime("%d-%m-%Y")
        draw.text(
            (info_x, info_y + 6 * line_height),
            f"Valid Until: {validity_date}",
            font=self.font_small,
            fill=self.SECONDARY_TEXT
        )
        
        # QR Code
        qr_data = f"{resident.card_id}|{resident.resident_id}|{resident.name}"
        qr_image = self.generate_qr_code(qr_data)
        qr_x, qr_y = self.CARD_WIDTH - 150, self.CARD_HEIGHT - 150
        card.paste(qr_image, (qr_x, qr_y))
        
        # Draw border
        draw.rectangle(
            [(0, 0), (self.CARD_WIDTH - 1, self.CARD_HEIGHT - 1)],
            outline=self.SECONDARY_TEXT,
            width=2
        )
        
        return card
    
    def save_card(self, resident, assignment=None, filepath=None):
        """Save card to file"""
        card = self.generate_card(resident, assignment)
        
        if filepath is None:
            filepath = f"card_{resident.resident_id}.png"
        
        card.save(filepath)
        return filepath
    
    def get_card_bytes(self, resident, assignment=None):
        """Get card as bytes (for direct viewing)"""
        card = self.generate_card(resident, assignment)
        
        img_io = BytesIO()
        card.save(img_io, 'PNG', quality=95)
        img_io.seek(0)
        
        return img_io
