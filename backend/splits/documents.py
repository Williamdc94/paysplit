"""PDF receipts and statements (reportlab).

Amounts are shown as "NGN 600,000.00": the built-in PDF fonts have no naira glyph. Account
numbers are masked to the last 4 digits; BVN/NIN never appear.

The statement's money lines come straight from the double-entry ledger (the user's
collection account), so opening balance + movements == closing balance, always.
"""

from datetime import date, datetime, time, timedelta
from io import BytesIO

from django.db.models import Sum
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ledger.models import AccountKind, LedgerAccount, LedgerEntry
from ledger.services import _sum_signed

from . import activity

PRIMARY = colors.HexColor("#33A6F5")
INK = colors.HexColor("#171918")
MUTED = colors.HexColor("#6B6F6C")
LINE = colors.HexColor("#E2E3DE")
SOFT = colors.HexColor("#F5F7F9")

MAX_STATEMENT_DAYS = 366

_styles = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_styles["Heading1"], fontName="Helvetica-Bold", fontSize=18, textColor=INK, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=_styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=INK,
                    spaceBefore=10, spaceAfter=6)
BODY = ParagraphStyle("body", parent=_styles["BodyText"], fontName="Helvetica", fontSize=9.5, textColor=INK, leading=13)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, textColor=MUTED, leading=11)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)


def ngn(kobo: int, signed: bool = False) -> str:
    sign = "-" if kobo < 0 else ("+" if signed and kobo > 0 else "")
    naira, rem = divmod(abs(int(kobo)), 100)
    return f"{sign}NGN {naira:,}.{rem:02d}"


def _local(dt) -> datetime:
    return timezone.localtime(dt) if dt else None


def fmt_dt(dt) -> str:
    return _local(dt).strftime("%d %b %Y, %H:%M") if dt else "-"


def fmt_short(dt) -> str:
    return _local(dt).strftime("%d/%m/%y %H:%M") if dt else "-"


def fmt_d(d: date) -> str:
    return d.strftime("%d %b %Y")


def _month_label(cycle_key: str) -> str:
    try:
        return date(int(cycle_key[:4]), int(cycle_key[5:7]), 1).strftime("%B %Y")
    except (TypeError, ValueError):
        return cycle_key


STATUS_LABELS = {
    "received": "Received", "settled": "Success", "succeeded": "Success", "pending_transfer": "Processing",
    "processing": "Processing", "failed": "Failed", "reversed": "Reversed",
    "skipped_insufficient_funds": "Skipped (not enough left)",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").capitalize())


def _header(story, title: str, subtitle: str):
    brand = Table([[Paragraph('<font color="#33A6F5">&#9679;</font> <b>PaySplit</b>', BODY),
                    Paragraph(f"<b>{title}</b>", RIGHT)]], colWidths=[90 * mm, 90 * mm])
    brand.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [brand, Spacer(1, 4 * mm), Paragraph(subtitle, SMALL), Spacer(1, 4 * mm)]


def _kv_table(rows, col1=55 * mm, col2=125 * mm):
    data = [[Paragraph(str(k), SMALL), Paragraph(str(v), BODY)] for k, v in rows]
    t = Table(data, colWidths=[col1, col2])
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINE),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def _grid(header, rows, widths, money_cols=()):
    data = [[Paragraph(f"<b>{h}</b>", SMALL) for h in header]]
    for row in rows:
        data.append([Paragraph(str(c), RIGHT if i in money_cols else BODY) for i, c in enumerate(row)])
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(15 * mm, 10 * mm, "PaySplit - every movement is recorded in a double-entry ledger. "
                                        "Account numbers are masked; BVN/NIN never appear.")
    canvas.drawRightString(195 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _build(story, title) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=18 * mm, title=title, author="PaySplit")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()


# --- receipt -------------------------------------------------------------------------

def receipt_rows(t: dict) -> list:
    """The same facts the web receipt shows, as (label, value) pairs."""
    skipped = t["status"].startswith("skipped")
    rows = [
        ("Status", status_label(t["status"])),
        ("Reference", t["reference"]),
        ("Date", fmt_dt(t["occurred_at"])),
        ("Type", {"pay_in": "Salary pay-in", "wallet": "Move to savings wallet"}.get(t["kind"], "Bank transfer to beneficiary")),
        ("Pay cycle", _month_label(t["cycle_key"])),
    ]
    rule = t.get("rule")
    if rule:
        value = ngn(rule["value"]) if rule["type"] == "fixed" else f"{rule['value'] / 100:g}%"
        basis = f" of {ngn(t['cycle_pay_in_amount'])}" if rule["type"] == "percent" and t.get("cycle_pay_in_amount") else ""
        rows.append(("Split rule", f"{rule['name'] + ': ' if rule.get('name') else ''}{value}{basis}"))
    dest = t["destination"]
    if dest["type"] == "beneficiary":
        rows += [("Recipient", dest.get("account_name") or dest["name"]),
                 ("Bank", f"{dest.get('bank_name', '')} {dest.get('account_number', '')}".strip())]
    elif dest["type"] == "wallet":
        rows.append(("Wallet", dest["name"]))
    else:
        rows.append(("Paid into", f"{dest.get('bank_name', '')} {dest.get('account_number', '')}".strip()))
    if t["kind"] == "pay_in":
        rows += [("Amount sent", ngn(t.get("gross_amount", t["amount"]))), ("Pay-in fee", ngn(t["fee"])),
                 ("Counted in split", "Yes" if t.get("counted_in_split") else "No (arrived after this month's split)")]
    elif t["kind"] == "beneficiary":
        rows.append(("Transfer fee", ngn(t["fee"])))
        if not skipped:
            rows.append(("Total from salary account", ngn(t["amount"] + t["fee"])))
    if skipped and t.get("requested_amount"):
        rows.append(("Requested", f"{ngn(t['requested_amount'])} (not enough left when this rule ran; nothing was sent)"))
    if t.get("failure_reason"):
        rows.append(("Reason", t["failure_reason"]))
    if t.get("completed_at") and t["kind"] != "pay_in":
        rows.append(("Completed", fmt_dt(t["completed_at"])))
    return rows


def receipt_pdf(user, t: dict) -> bytes:
    story = []
    _header(story, "Transaction receipt", f"Issued to {user.full_name or user.email} on {fmt_dt(timezone.now())}")
    skipped = t["status"].startswith("skipped")
    amount = t.get("requested_amount", 0) if skipped else t["amount"]
    sign = "+" if t["direction"] == "in" else "-"
    headline = f"{sign}{ngn(amount)}"
    to = "Received from salary" if t["direction"] == "in" else f"To {t['title']}"
    story += [Paragraph(headline if not skipped else f"<strike>{headline}</strike>", H1), Paragraph(to, BODY),
              Spacer(1, 6 * mm), _kv_table(receipt_rows(t))]
    return _build(story, f"PaySplit receipt {t['reference']}")


# --- statement -----------------------------------------------------------------------

class StatementError(ValueError):
    pass


def validate_period(date_from: date | None, date_to: date | None, today: date | None = None):
    today = today or timezone.localdate()
    if not date_from or not date_to:
        raise StatementError("Choose a start and end date.")
    if date_from > date_to:
        raise StatementError("The start date must be on or before the end date.")
    if date_to > today:
        raise StatementError("The end date can't be in the future.")
    if (date_to - date_from).days + 1 > MAX_STATEMENT_DAYS:
        raise StatementError("A statement can cover at most one year.")


def _bounds(date_from: date, date_to: date):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
    end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
    return start, end


def statement_data(user, date_from: date, date_to: date) -> dict:
    start, end = _bounds(date_from, date_to)
    collection = LedgerAccount.objects.filter(user=user, kind=AccountKind.COLLECTION).first()
    entries = []
    opening = closing = 0
    if collection is not None:
        opening = _sum_signed(LedgerEntry.objects.filter(account=collection, created_at__lt=start))
        running = opening
        qs = (LedgerEntry.objects.filter(account=collection, created_at__gte=start, created_at__lt=end)
              .select_related("transaction").order_by("created_at", "id"))
        for e in qs:
            signed = e.amount if e.direction == LedgerEntry.Direction.CREDIT else -e.amount
            running += signed
            entries.append({"at": e.created_at, "description": e.transaction.description or e.transaction.get_kind_display(),
                            "reference": e.transaction.reference, "signed": signed, "balance": running})
        closing = running
    money_in = sum(e["signed"] for e in entries if e["signed"] > 0)
    money_out = -sum(e["signed"] for e in entries if e["signed"] < 0)

    rows, _ = activity.activity_feed(user, date_from=date_from, date_to=date_to)
    items = [activity.feed_item(r) for r in rows]
    items.reverse()  # oldest first reads naturally on paper

    wallets = []
    for acc in LedgerAccount.objects.filter(user=user, kind=AccountKind.SAVINGS).order_by("name"):
        wallets.append((acc.name, _sum_signed(LedgerEntry.objects.filter(account=acc, created_at__lt=end))))

    totals = {
        "received": sum(i["amount"] for i in items if i["kind"] == "pay_in"),
        "to_wallets": sum(i["amount"] for i in items if i["kind"] == "wallet" and i["status"] == "settled"),
        "to_beneficiaries": sum(i["amount"] for i in items if i["kind"] == "beneficiary" and i["status"] == "succeeded"),
        "fees": LedgerEntry.objects.filter(account__user=user, account__kind=AccountKind.FEES,
                                           created_at__gte=start, created_at__lt=end)
        .aggregate(s=Sum("amount"))["s"] or 0,
    }
    assert opening + money_in - money_out == closing  # ledger invariant, never silently wrong
    return {"opening": opening, "closing": closing, "money_in": money_in, "money_out": money_out,
            "entries": entries, "items": items, "wallets": wallets, "totals": totals}


def statement_pdf(user, date_from: date, date_to: date) -> bytes:
    data = statement_data(user, date_from, date_to)
    account = getattr(user, "collection_account", None)
    story = []
    _header(story, "Account statement", f"{fmt_d(date_from)} to {fmt_d(date_to)} - generated {fmt_dt(timezone.now())}")

    holder = [("Account holder", user.full_name or "-"), ("Email", user.email)]
    if account is not None and account.account_number:
        holder.append(("Salary account", f"{account.bank_name} ******{account.account_number[-4:]}"))
    story += [_kv_table(holder), Paragraph("Salary account balance (unallocated)", H2),
              _kv_table([("Opening balance", ngn(data["opening"])), ("Money in", ngn(data["money_in"])),
                         ("Money out", ngn(data["money_out"])), ("Closing balance", f"<b>{ngn(data['closing'])}</b>")])]

    t = data["totals"]
    story += [Paragraph("Summary of activity", H2),
              _kv_table([("Salary received", ngn(t["received"])), ("Moved to savings wallets", ngn(t["to_wallets"])),
                         ("Sent to beneficiaries (completed)", ngn(t["to_beneficiaries"])), ("Fees", ngn(t["fees"]))])]

    story.append(Paragraph("Transactions", H2))
    if data["items"]:
        rows = [(fmt_short(i["occurred_at"]), i["title"] or "-", activity_kind(i["kind"]), status_label(i["status"]),
                 ngn(i["signed_amount"], signed=True)) for i in data["items"]]
        story.append(_grid(["Date", "Description", "Type", "Status", "Amount"], rows,
                           [32 * mm, 58 * mm, 26 * mm, 30 * mm, 34 * mm], money_cols=(4,)))
    else:
        story.append(Paragraph("No transactions in this period.", BODY))

    story.append(Paragraph("Salary account movements (ledger)", H2))
    if data["entries"]:
        rows = [(fmt_short(e["at"]), e["description"], ngn(e["signed"], signed=True), ngn(e["balance"]))
                for e in data["entries"]]
        story.append(_grid(["Date", "Description", "Amount", "Balance"], rows,
                           [32 * mm, 82 * mm, 33 * mm, 33 * mm], money_cols=(2, 3)))
    else:
        story.append(Paragraph("No movements in this period.", BODY))

    if data["wallets"]:
        story += [Paragraph(f"Savings wallet balances on {fmt_d(date_to)}", H2),
                  _kv_table([(name, ngn(balance)) for name, balance in data["wallets"]])]
    return _build(story, f"PaySplit statement {date_from} to {date_to}")


def activity_kind(kind: str) -> str:
    return {"pay_in": "Salary in", "wallet": "Wallet", "beneficiary": "Transfer"}.get(kind, kind)
