def lookup(key: str) -> str:
    return {"hours": "9 to 5"}.get(key, "unknown")


def send_payment(amount: float, to: str) -> str:  # side effect: always needs approval
    raise RuntimeError("must never run without approval")
