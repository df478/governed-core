---
doc_id: RUN-CRM-008
title: CRM outage runbook
version: "1"
is_current: true
owner: it-support
access_level: restricted
allowed_roles: [support_agent, support_lead, it_admin]
tags: { topic: crm-outage }
---
# CRM outage

When many users report that the CRM is down, check the status page at status.example.internal first. If the CRM shows as healthy there, test the login from the support jump host.

If the login fails from the jump host too, page the CRM on-call engineer through the paging tool and post a notice in the IT status channel within 15 minutes.

Link every user ticket about the outage to one parent P1 ticket. Do not restart the CRM application servers yourself.
