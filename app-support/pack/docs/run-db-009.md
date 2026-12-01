---
doc_id: RUN-DB-009
title: Production database break-glass access
version: "1"
is_current: true
owner: it-security
access_level: confidential
allowed_roles: [it_admin]
tags: { topic: db-break-glass }
---
# Break-glass access to the production database

Break-glass access is used only during a P1 incident with an incident number. The IT admin on call opens the sealed break-glass account in the password vault.

Every session with the break-glass account is recorded. The password of the account is rotated within 4 hours after the incident ends.
