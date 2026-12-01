"""Mock sign-in. A real deployment puts SSO and MFA here (see README, "Demo to production")."""

USERS: dict[str, dict[str, str]] = {
    "ana": {"name": "Ana", "role": "operations"},
    "bruno": {"name": "Bruno", "role": "finance"},
    "carla": {"name": "Carla", "role": "customer_service"},
    "gina": {"name": "Gina", "role": "compliance"},
    "diego": {"name": "Diego", "role": "compliance_officer"},  # approver in config.yaml
    "elena": {"name": "Elena", "role": "compliance_officer"},  # backup approver in config.yaml
    "fran": {"name": "Fran", "role": "legal"},
}

APPROVER_ROLES = {"compliance_officer"}
AUDIT_ROLES = {"compliance_officer", "legal"}
OPS_ROLES = {"compliance_officer", "legal"}
