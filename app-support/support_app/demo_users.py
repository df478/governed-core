"""Mock sign-in. A real deployment puts SSO and MFA here (see README, "Demo to production")."""

USERS: dict[str, dict[str, str]] = {
    "ana": {"name": "Ana", "role": "employee"},
    "pablo": {"name": "Pablo", "role": "employee"},
    "sofia": {"name": "Sofia", "role": "support_agent"},
    "lucia": {"name": "Lucia", "role": "support_lead"},  # approver in config.yaml
    "marco": {"name": "Marco", "role": "support_lead"},  # backup approver in config.yaml
    "ivan": {"name": "Ivan", "role": "it_admin"},
}

QUEUE_ROLES = {"support_agent", "support_lead", "it_admin"}
APPROVER_ROLES = {"support_lead"}
AUDIT_ROLES = {"support_lead", "it_admin"}
OPS_ROLES = {"support_lead", "it_admin"}
