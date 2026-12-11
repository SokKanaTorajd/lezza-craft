"""WhatsApp deep-link builders (the CS number & bank account come from admin-managed settings)."""

from __future__ import annotations

from typing import Optional
from urllib.parse import quote

from app.config import settings
from app.models.order import Order
from app.models.workshop import WorkshopRegistration, WorkshopSession
from app.schemas.common import phone_to_wa_number
from app.utils.formatting import format_id_date, format_idr


def _site_contact():
    from app.services.site_service import load_site_contact

    return load_site_contact()


def build_wa_url(message: str, phone: Optional[str] = None) -> str:
    target = phone_to_wa_number(phone) if phone else _site_contact().wa_number
    return f"https://wa.me/{target}?text={quote(message)}"


def build_product_quick_wa_url(product_name: str, price: int) -> str:
    msg = (
        f"Halo Kak Admin {settings.BRAND_NAME}!\n"
        f"Saya tertarik memesan:\n"
        f"- Produk: *{product_name}* ({format_idr(price)})\n\n"
        f"Apakah masih tersedia dan bisa request warna? Terima kasih!"
    )
    return build_wa_url(msg)


def build_order_wa_url(order: Order, tracking_url: str) -> str:
    contact = _site_contact()
    lines = [
        f"Halo Kak Admin {settings.BRAND_NAME}!",
        f"Saya baru saja membuat pesanan *{order.order_code}*:",
        f"- Nama: {order.customer_name}",
        f"- Metode: {order.delivery_method.replace('_', ' ')}",
    ]
    for item in order.items:
        lines.append(f"  • {item.product_name} x{item.quantity} ({format_idr(item.subtotal)})")
    if order.discount_amount > 0:
        lines.append(f"- Promo ({order.promo_code}): -{format_idr(order.discount_amount)}")
    lines.append(f"- Total: *{format_idr(order.total_amount)}*")
    if order.payment_option == "DP_50":
        lines.append(f"- Pilihan Bayar: DP 50% (*{format_idr(order.dp_amount)}*)")
    else:
        lines.append(f"- Pilihan Bayar: Bayar Lunas (*{format_idr(order.total_amount)}*)")
    lines.append(f"- Rekening Transfer: {contact.bank_line}")
    if tracking_url:
        lines.append(f"- Cek Status: {tracking_url}")
    lines.append("\nBerikut saya lampirkan bukti transfernya ya Kak. Terima kasih!")
    return build_wa_url("\n".join(lines))


def build_workshop_registration_wa_url(reg: WorkshopRegistration, session: WorkshopSession, tracking_url: str) -> str:
    contact = _site_contact()
    pay_note = (
        f"Transfer ke {contact.bank_line} (bukti transfer saya lampirkan)"
        if reg.payment_method == "TRANSFER_SEKARANG"
        else "Bayar di tempat saat hari kelas"
    )
    msg = (
        f"Halo Kak Admin {settings.BRAND_NAME}!\n"
        f"Saya ingin konfirmasi pendaftaran *Pop-Up Class*:\n"
        f"- Kode Daftar: *{reg.reg_code}*\n"
        f"- Kelas: {session.title}\n"
        f"- Jadwal: {format_id_date(session.session_date)}, {session.start_time} WIB ({session.venue_name})\n"
        f"- Peserta: {reg.participant_name} ({reg.participant_age_group})\n"
        f"- Jumlah Kursi: {reg.seats}\n"
        f"- Total: *{format_idr(reg.total_amount)}*\n"
        f"- Pembayaran: {pay_note}\n"
        f"- Kartu Peserta: {tracking_url}\n\n"
        f"Sampai jumpa di kelas!"
    )
    return build_wa_url(msg)


def build_workshop_reminder_wa_url(reg: WorkshopRegistration, session: WorkshopSession) -> str:
    """1-click WhatsApp message from admin to confirm a participant's attendance."""
    msg = (
        f"Halo Kak {reg.participant_name}!\n"
        f"Kami dari *{settings.BRAND_NAME}* ingin memastikan kehadiran Kakak di Pop-Up Class:\n"
        f"- Kelas: *{session.title}*\n"
        f"- Jadwal: {format_id_date(session.session_date)}, pukul {session.start_time} WIB ({session.duration_hours} jam)\n"
        f"- Lokasi: {session.venue_name}\n"
        f"- Kode Peserta: {reg.reg_code}\n\n"
        f"Apakah Kakak bisa hadir? Jika berhalangan, kabari kami ya — tersedia opsi ganti jadwal atau refund."
    )
    return build_wa_url(msg, phone=reg.participant_phone)


def build_collab_quick_wa_url(collab_type: str = "Pop-Up Class / Kolaborasi Kafe") -> str:
    msg = (
        f"Halo Kak Admin {settings.BRAND_NAME}!\n"
        f"Saya tertarik mengajukan kolaborasi *{collab_type}*.\n"
        f"Boleh diskusi lebih lanjut mengenai konsep, jadwal, dan paketnya?"
    )
    return build_wa_url(msg)
