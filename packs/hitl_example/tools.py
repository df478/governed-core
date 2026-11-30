CALLS: list[dict] = []  # tests read this to count real runs


def send_payment(amount: float, to: str, approved_by: str | None = None) -> str:
    CALLS.append({"amount": amount, "to": to, "approved_by": approved_by})
    return "sent"
