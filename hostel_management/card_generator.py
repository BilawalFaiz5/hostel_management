import os
from io import BytesIO

try:
    import qrcode
except ImportError:  # keep the app running even if qrcode is not installed
    qrcode = None
from PIL import Image, ImageDraw, ImageFont


class HostelCardGenerator:
    """
    PNG-only hostel ID card generator.

    PDF functionality is intentionally not included.
    """

    CARD_WIDTH = 1000
    CARD_HEIGHT = 620

    HEADER_HEIGHT = 105

    BG = (248, 250, 252)
    HEADER_BG = (17, 94, 163)
    HEADER_DARK = (12, 68, 118)
    TEXT = (25, 35, 45)
    MUTED = (95, 105, 115)
    WHITE = (255, 255, 255)
    BORDER = (210, 218, 226)
    ACCENT = (17, 94, 163)

    def _font(self, size, bold=False):
        candidates = []

        if bold:
            candidates += [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            ]
        else:
            candidates += [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            ]

        candidates += [
            "arialbd.ttf" if bold else "arial.ttf",
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        ]

        for path in candidates:
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue

        return ImageFont.load_default()

    def generate_qr_code(self, data):
        if qrcode is None:
            box = Image.new("RGB", (155, 155), "white")
            d = ImageDraw.Draw(box)
            d.rectangle((0, 0, 154, 154), outline=(150, 150, 150), width=2)
            d.text((28, 70), "pip install qrcode", fill=(120, 120, 120), font=self._font(13))
            return box
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(data or "")
        qr.make(fit=True)

        image = qr.make_image(
            fill_color="black",
            back_color="white"
        ).convert("RGB")

        return image.resize((155, 155), Image.Resampling.LANCZOS)

    def _resolve_photo_path(self, resident):
        raw = getattr(resident, "profile_photo", None)

        if not raw:
            return None

        raw = str(raw)

        if os.path.isabs(raw) and os.path.isfile(raw):
            return raw

        candidates = [
            raw,
            os.path.join("static", raw),
            os.path.join("static", "uploads", raw),
            os.path.join("uploads", raw),
        ]

        # Also support values already containing "static/".
        normalized = raw.replace("\\", "/")
        if normalized.startswith("static/"):
            candidates.append(normalized)

        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate

        return None

    def _load_photo(self, resident):
        path = self._resolve_photo_path(resident)

        if not path:
            return None

        try:
            image = Image.open(path).convert("RGB")
            return image
        except Exception:
            return None

    def _fit_crop(self, image, width, height):
        ratio = max(width / image.width, height / image.height)

        new_size = (
            int(image.width * ratio),
            int(image.height * ratio)
        )

        image = image.resize(
            new_size,
            Image.Resampling.LANCZOS
        )

        left = (image.width - width) // 2
        top = (image.height - height) // 2

        return image.crop(
            (left, top, left + width, top + height)
        )

    def _draw_centered(self, draw, text, y, font, width, fill):
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        x = (width - text_width) // 2
        draw.text((x, y), text, font=font, fill=fill)

    def generate_card(self, resident, card=None, assignment=None):
        canvas = Image.new(
            "RGB",
            (self.CARD_WIDTH, self.CARD_HEIGHT),
            self.BG
        )

        draw = ImageDraw.Draw(canvas)

        # Outer border
        draw.rounded_rectangle(
            (5, 5, self.CARD_WIDTH - 5, self.CARD_HEIGHT - 5),
            radius=22,
            outline=self.BORDER,
            width=3
        )

        # Header
        draw.rounded_rectangle(
            (7, 7, self.CARD_WIDTH - 7, self.HEADER_HEIGHT),
            radius=18,
            fill=self.HEADER_BG
        )

        title_font = self._font(34, True)
        sub_font = self._font(17, False)

        self._draw_centered(
            draw,
            "HOSTEL MANAGEMENT SYSTEM",
            22,
            title_font,
            self.CARD_WIDTH,
            self.WHITE
        )

        self._draw_centered(
            draw,
            "RESIDENT ID CARD",
            68,
            sub_font,
            self.CARD_WIDTH,
            self.WHITE
        )

        # Photo
        photo_x, photo_y = 45, 145
        photo_w, photo_h = 190, 235

        draw.rounded_rectangle(
            (
                photo_x - 4,
                photo_y - 4,
                photo_x + photo_w + 4,
                photo_y + photo_h + 4
            ),
            radius=12,
            fill=self.WHITE,
            outline=self.BORDER,
            width=2
        )

        photo = self._load_photo(resident)

        if photo:
            photo = self._fit_crop(
                photo,
                photo_w,
                photo_h
            )
            canvas.paste(photo, (photo_x, photo_y))
        else:
            placeholder_font = self._font(23, True)
            self._draw_centered(
                draw,
                "PHOTO",
                photo_y + 100,
                placeholder_font,
                photo_x * 2 + photo_w,
                self.MUTED
            )

        # Resident information
        info_x = 275
        value_x = 455

        label_font = self._font(17, True)
        value_font = self._font(19, False)
        name_font = self._font(29, True)

        draw.text(
            (info_x, 145),
            str(resident.name or "—"),
            font=name_font,
            fill=self.HEADER_DARK
        )

        rows = [
            ("Resident ID", getattr(resident, "resident_id", None)),
            ("Card ID", getattr(resident, "card_id", None)),
            ("Type", getattr(resident, "resident_type", None)),
            ("Department", getattr(resident, "department", None)),
            ("Status", getattr(resident, "status", None)),
        ]

        y = 195

        for label, value in rows:
            draw.text(
                (info_x, y),
                label,
                font=label_font,
                fill=self.MUTED
            )
            draw.text(
                (value_x, y),
                str(value or "—"),
                font=value_font,
                fill=self.TEXT
            )
            y += 43

        # Room / bed
        room_number = "—"
        bed_number = "—"

        if assignment and getattr(assignment, "bed", None):
            bed = assignment.bed

            if getattr(bed, "room", None):
                room_number = getattr(
                    bed.room,
                    "room_number",
                    "—"
                )

            bed_number = getattr(
                bed,
                "bed_number",
                "—"
            )

        draw.text(
            (info_x, 420),
            "Room",
            font=label_font,
            fill=self.MUTED
        )
        draw.text(
            (value_x, 420),
            str(room_number),
            font=value_font,
            fill=self.TEXT
        )

        draw.text(
            (info_x, 462),
            "Bed",
            font=label_font,
            fill=self.MUTED
        )
        draw.text(
            (value_x, 462),
            str(bed_number),
            font=value_font,
            fill=self.TEXT
        )

        # Card dates
        if card:
            issue = card.issue_date.strftime("%d-%m-%Y") if card.issue_date else "—"
            expiry = card.expiry_date.strftime("%d-%m-%Y") if card.expiry_date else "—"
        else:
            issue = "—"
            expiry = "—"

        draw.text(
            (45, 515),
            f"Issue: {issue}",
            font=self._font(16, False),
            fill=self.MUTED
        )

        draw.text(
            (45, 550),
            f"Expiry: {expiry}",
            font=self._font(16, False),
            fill=self.MUTED
        )

        # QR
        qr_data = (
            getattr(card, "qr_data", None)
            if card else
            f"HOSTEL-ID-CARD|Card ID:{resident.card_id}|Resident ID:{resident.resident_id}|Name:{resident.name}"
        )

        qr_image = self.generate_qr_code(qr_data)

        qr_x = self.CARD_WIDTH - 195
        qr_y = self.CARD_HEIGHT - 185

        canvas.paste(qr_image, (qr_x, qr_y))

        draw.text(
            (qr_x + 7, qr_y + 158),
            "SCAN TO VERIFY",
            font=self._font(14, True),
            fill=self.MUTED
        )

        return canvas

    def get_card_bytes(self, resident, card=None, assignment=None):
        image = self.generate_card(
            resident=resident,
            card=card,
            assignment=assignment
        )

        output = BytesIO()
        image.save(output, format="PNG")
        output.seek(0)

        return output
