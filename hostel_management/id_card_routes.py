from flask import Blueprint, render_template, send_file, url_for
from io import BytesIO

from models import db, Resident, ResidentCard
from card_generator import HostelCardGenerator


id_cards_bp = Blueprint(
    "id_cards",
    __name__,
    url_prefix="/id-cards"
)


def _get_or_create_card(resident):
    """
    Return the resident's separate ResidentCard record.
    Existing residents get a card record automatically on first access.
    """
    card = ResidentCard.query.filter_by(resident_id=resident.id).first()

    if card is None:
        # Existing Resident rows already have card_id, so the new table
        # can be introduced without changing the existing resident table.
        card = ResidentCard.create_for_resident(resident)
        db.session.add(card)
        db.session.commit()
    else:
        # Keep QR data synchronized if resident information changed.
        expected_qr = (
            f"HOSTEL-ID-CARD|"
            f"Card ID:{resident.card_id}|"
            f"Resident ID:{resident.resident_id}|"
            f"Name:{resident.name}"
        )
        if card.qr_data != expected_qr:
            card.qr_data = expected_qr
            db.session.commit()

    return card


@id_cards_bp.route("/")
def index():
    """
    ID Card module list:
    all residents + their basic data + Card button.
    """
    residents = Resident.query.order_by(Resident.name.asc()).all()

    # Existing residents may not have a row in resident_cards yet.
    # Do not create all cards merely by opening the list.
    cards = {
        card.resident_id: card
        for card in ResidentCard.query.all()
    }

    return render_template(
        "id_cards/list.html",
        residents=residents,
        cards=cards
    )


@id_cards_bp.route("/<int:resident_id>")
def view_card(resident_id):
    """Show one resident's complete ID card."""
    resident = Resident.query.get_or_404(resident_id)
    card = _get_or_create_card(resident)

    assignment = resident.get_active_assignment()

    generator = HostelCardGenerator()
    card_image = generator.get_card_bytes(
        resident=resident,
        card=card,
        assignment=assignment
    )

    image_base64 = __import__("base64").b64encode(
        card_image.getvalue()
    ).decode("utf-8")

    return render_template(
        "id_cards/card.html",
        resident=resident,
        card=card,
        assignment=assignment,
        card_image=image_base64
    )


@id_cards_bp.route("/<int:resident_id>/download")
def download_card(resident_id):
    """Download the generated ID card as PNG."""
    resident = Resident.query.get_or_404(resident_id)
    card = _get_or_create_card(resident)
    assignment = resident.get_active_assignment()

    generator = HostelCardGenerator()
    image_bytes = generator.get_card_bytes(
        resident=resident,
        card=card,
        assignment=assignment
    )

    return send_file(
        image_bytes,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"hostel_card_{resident.resident_id}.png"
    )
