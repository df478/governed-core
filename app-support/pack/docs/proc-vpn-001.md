---
doc_id: PROC-VPN-001
title: Fix VPN disconnects
version: "2"
is_current: true
owner: it-support
access_level: internal
allowed_roles: [employee, support_agent, support_lead, it_admin]
tags: { topic: vpn }
---
# VPN keeps disconnecting

If the VPN keeps disconnecting, first check that your laptop is on a stable network and not on a guest or hotel network that blocks VPN traffic.

Quit the VPN client completely and start it again. Then sign in with your company account and approve the MFA prompt on your phone.

If the VPN still disconnects, open the VPN client settings and switch the protocol from automatic to TCP. Save and connect again.

Restart the laptop after any VPN client update. An update that is not finished causes repeated disconnects.

If the VPN still fails after these steps, open a ticket with the error code shown by the VPN client.
