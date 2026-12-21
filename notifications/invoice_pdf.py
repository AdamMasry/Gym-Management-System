"""The invoice PDF attached to the payment email (Design 1: dark band with the pulse line)."""
from io import BytesIO

from django.utils import timezone
from django.utils.dateformat import format as format_date
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

DARK = HexColor("#111315")
ORANGE = HexColor("#e8643a")
LIGHT = HexColor("#eef0ec")
MUTED = HexColor("#5a6168")
MUTED_ON_DARK = HexColor("#a3aab1")
LINE = HexColor("#d9dcd6")
TEXT = HexColor("#15181b")
GREEN = HexColor("#4cc38a")


def money(amount):
    return f"{amount:,.2f} EGP"


def invoice_pdf(payment):
    """Returns the invoice as PDF bytes."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    left, right = 56, width - 56
    member = payment.member
    membership = payment.membership
    paid_at = timezone.localtime(payment.payment_date)
    pdf.setTitle(f"Invoice {payment.invoice_number[:8]}")
    pdf.setAuthor("Nabd Gym")

    # Dark band
    band = 190
    pdf.setFillColor(DARK)
    pdf.rect(0, height - band, width, band, stroke=0, fill=1)
    pdf.setFont("Helvetica-Bold", 22)
    pdf.setFillColor(ORANGE)
    pdf.drawString(left, height - 56, "N")
    pdf.setFillColor(LIGHT)
    pdf.drawString(left + pdf.stringWidth("N", "Helvetica-Bold", 22), height - 56, "abd")
    pdf.setFont("Helvetica-Bold", 11)
    pdf.setFillColor(GREEN)
    pdf.drawRightString(right, height - 54, "Paid")

    # Pulse line
    mid = height - 92
    scale = (right - left) / 400
    points = [(0, 0), (150, 0), (160, 10), (174, -12), (186, 14), (198, -12), (208, 0), (400, 0)]
    pdf.setStrokeColor(ORANGE)
    pdf.setLineWidth(1.5)
    path = pdf.beginPath()
    path.moveTo(left, mid)
    for x, y in points[1:]:
        path.lineTo(left + x * scale, mid + y)
    pdf.drawPath(path, stroke=1, fill=0)

    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(MUTED_ON_DARK)
    pdf.drawString(left, height - 130, "Invoice")
    pdf.drawRightString(right, height - 130, "Paid on")
    pdf.setFont("Helvetica-Bold", 20)
    pdf.setFillColor(LIGHT)
    pdf.drawString(left, height - 156, payment.invoice_number[:8])
    pdf.setFont("Helvetica", 11)
    pdf.drawRightString(right, height - 154, format_date(paid_at, "M j, Y, H:i"))

    # Billed to and from
    y = height - band - 44
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(MUTED)
    pdf.drawString(left, y, "Billed to")
    pdf.drawString(width / 2, y, "From")
    pdf.setFont("Helvetica", 11)
    pdf.setFillColor(TEXT)
    rows_left = [member.get_full_name() or member.email, member.email, f"Member #{member.pk}"]
    rows_right = ["Nabd Gym", "Open every day, 6:00 AM to 12:00 AM"]
    for index, text in enumerate(rows_left):
        pdf.drawString(left, y - 18 - index * 16, text)
    for index, text in enumerate(rows_right):
        pdf.drawString(width / 2, y - 18 - index * 16, text)

    # Lines
    y -= 96
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(MUTED)
    pdf.drawString(left, y, "Item")
    pdf.drawString(left + 230, y, "Dates")
    pdf.drawRightString(right, y, "Amount")
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.75)
    pdf.line(left, y - 8, right, y - 8)

    def item(y, title, note, dates, amount):
        pdf.setFont("Helvetica", 11)
        pdf.setFillColor(TEXT)
        pdf.drawString(left, y, title)
        pdf.drawString(left + 230, y, dates)
        pdf.drawRightString(right, y, amount)
        pdf.setFont("Helvetica", 9)
        pdf.setFillColor(MUTED)
        pdf.drawString(left, y - 14, note)
        pdf.line(left, y - 26, right, y - 26)

    y -= 30
    dates = ""
    if membership:
        dates = f"{format_date(membership.start_date, 'M j, Y')} to {format_date(membership.end_date, 'M j, Y')}"
    item(y, f"{payment.plan.name} membership", f"{payment.plan.duration_days} days", dates, money(payment.subtotal))
    if payment.promo_code_id:
        y -= 44
        note = "Member-only code" if payment.promo_code.member_id else "Promo code"
        item(y, f"Promo code {payment.promo_code.code}", note, "", f"-{money(payment.discount_amount)}")

    # Totals
    y -= 56
    box_left = right - 220
    totals = [
        ("Subtotal", money(payment.subtotal)),
        ("Discount", f"-{money(payment.discount_amount)}"),
        ("Method", payment.get_payment_method_display()),
    ]
    pdf.setFont("Helvetica", 11)
    for label, value in totals:
        pdf.setFillColor(MUTED)
        pdf.drawString(box_left, y, label)
        pdf.setFillColor(TEXT)
        pdf.drawRightString(right, y, value)
        y -= 20
    pdf.setStrokeColor(TEXT)
    pdf.setLineWidth(1.5)
    pdf.line(box_left, y + 6, right, y + 6)
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(box_left, y - 16, "Paid")
    pdf.drawRightString(right, y - 16, money(payment.amount))

    # Footer
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.75)
    pdf.line(left, 72, right, 72)
    pdf.setFont("Helvetica", 8.5)
    pdf.setFillColor(MUTED)
    pdf.drawString(left, 54, f"Full invoice number {payment.invoice_number}")
    pdf.drawRightString(right, 54, "Keep this receipt for your records")

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()