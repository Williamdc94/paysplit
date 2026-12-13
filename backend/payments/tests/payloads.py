"""HePaid webhook payloads shaped like the documented events."""

import uuid


def wallet_credited(wallet_reference, amount, *, reference=None, fee=0, fee_paid_by="Organization",
                    paid_at="2026-12-15T09:00:00+00:00", status="Succeeded", event_id=None):
    return {
        "id": event_id or str(uuid.uuid4()),
        "type": "wallet.credited",
        "createdAt": paid_at,
        "mode": "Test",
        "data": {
            "transaction": {
                "id": str(uuid.uuid4()), "reference": reference or f"va-MNFY-{uuid.uuid4().hex[:10]}",
                "mode": "Test", "status": status, "amount": amount, "currency": "NGN", "amountPaid": amount,
                "amountRefunded": 0, "fee": fee, "feeBearer": "Organization", "amountDue": amount,
                "paymentMethod": "BankTransfer", "gateway": "monnify", "paidAt": paid_at,
                "source": "VirtualAccount", "feePaidBy": fee_paid_by, "description": "Salary",
            },
            "wallet": {"reference": wallet_reference, "status": "Active", "currency": "NGN",
                       "balance": {"available": amount - (fee if fee_paid_by == "Recipient" else 0),
                                   "inTransit": 0}},
        },
    }


def transfer_event(transfer, status, *, failure_reason=None, fee=None, event_id=None):
    data = dict(transfer)
    data["status"] = status
    data["failureReason"] = failure_reason
    if fee is not None:
        data["fee"] = fee
    return {
        "id": event_id or str(uuid.uuid4()),
        "type": {"Succeeded": "transfer.succeeded", "Failed": "transfer.failed",
                 "Reversed": "transfer.reversed"}[status],
        "createdAt": "2026-12-15T09:05:00+00:00",
        "mode": "Test",
        "data": data,
    }
