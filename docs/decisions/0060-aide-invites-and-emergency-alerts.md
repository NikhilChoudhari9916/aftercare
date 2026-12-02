# ADR-0060: Aide invites, and emergency alerts to an aide the patient chooses

- **Status:** Accepted by the project owner's request, 2026-11-30. Teammate review is still needed.
  The role, the invites and the alerts are built; the screens are a separate change.
- **Date:** 2026-11-30
- **Deciders:** Nikhil (project owner)
- **Supersedes:** the permission table of ADR-0032. The aide is still invited by email and gets a
  limited role; the role is now narrower (below) and the aide can receive alerts.

## Context

ADR-0032 decided the aide's role and permissions, but no way to create an aide existed outside a test.
The owner also wants the aide to be told when the patient asks something that may be an emergency, so
the aide can come to help.

## Decision

### The aide's role is narrower (built)

The owner's decision, 2026-11-30: **an aide sees the patient's schedule, and receives the emergency
alerts the patient chooses to share. Nothing else.**

| Action | Patient (owner) | Aide |
|---|---|---|
| See the schedule (medicines by time, visits) | yes | **yes** |
| Receive emergency alerts the patient turned on | n/a | **yes** |
| See the summary, Recommendations, the calendar file or the confirmation screen | yes | no |
| Ask questions | yes | no |
| Upload, confirm or edit papers; reminder times and visit plans; invite or remove aides | yes | no |

ADR-0032 also let an aide read the summary, ask questions, and log doses and saved questions. Those are
removed: the aide sees only what they need to help, and the patient shares less. The dose and saved-question
records of ADR-0029 and ADR-0030 are the patient's own. The server refuses every other route with 403.

### Invites (built)

- **Owner-only routes:** `POST /patients/{id}/invites` (an email), `GET /patients/{id}/access` (who has
  access and who has an open invitation), `DELETE /patients/{id}/invites/{invite_id}` (cancel an
  invitation) and `DELETE /patients/{id}/access/{user_id}` (revoke an aide).
- **For the person invited:** `GET /invites/pending` lists invitations addressed to the verified email
  they signed in with (the inviter's name and the expiry only, nothing about the papers), and
  `POST /invites/{invite_id}/accept` accepts one.
- **An invitation is stored in a new `Invite` table** (email in lower case, who invited, status, expiry),
  because the person invited may not have signed in yet and `create_all` cannot add columns to an
  existing table. It expires after `invite_days` (7). A person with access plus open invitations is
  capped at `max_aides_per_patient` (5).
- **Accepting needs the matching verified email.** An unknown, expired, used or other-person invite all
  return the same 404, so invite IDs cannot be probed. A revoked aide can be invited and accept again.
- **Revoking takes effect on the aide's next request** because every request re-reads the access row, and
  it clears that aide's earlier conversation about the patient from session memory (ADR-0031).
- **The access log records each step with IDs only** (`INVITED` and `INVITE_REVOKED` name the owner who
  acted; `INVITE_ACCEPTED` and `ACCESS_REVOKED` name the aide). No email address is logged.
- **The aide finds out about an invitation from the patient.** The app sends no email for invitations. When
  the aide signs in with the invited address, the app shows the pending invitation.

### The screens (built)

- **People** (`/access`, in the patient's menu): invite an aide by email, with a plain note that the app
  does not email the invitation, that the exact Google address is needed, and that anyone using the
  patient's own login is the patient. Each aide shows two alert switches (emergencies; care team questions,
  which can be on only while emergencies are), a **send a test email** button, and **remove access** behind
  a confirmation. Open invitations can be cancelled.
- **Home:** a person with a pending invitation sees who invited them and an **Accept** button, which takes
  them to that schedule. A person who helps someone sees "People you help" with a link to each schedule.
- **The schedule page takes a patient** (`?patient=`), so an aide sees the patient who invited them, not
  their own (the review's FIND-005). It shows "You are viewing Alex's schedule as an aide. You can see it,
  but not change it.", and hides the reminder form and the calendar file. `/me` now carries the
  patient's name for each patient a person may see.
- **The summary, Recommendations and Ask pages are the patient's own.** An aide who is also a patient
  sees their own papers there, never the person they help.

### Emergency alerts (built)

- **The patient chooses.** Alerts are off until the patient turns them on for a named aide, and the patient
  can turn them off at any time.
- **Tier 1 by default, Tier 2 optional,** per aide.
- **Never before or instead of the patient's own reply.** The patient always sees the fixed 911 text or the
  care team line first. The alert is sent afterwards, as a background job on the bounded queue (ADR-0058).
  A failed email changes nothing the patient sees, and a full queue skips the alert.
- **No alert from our own errors.** When the safety classifier fails or times out the gate defaults to
  Tier 2. That must never email anyone: only a Tier 2 decided by the keyword rules, or by a classifier
  that really ran, counts.
- **At most one alert per aide every 30 minutes.**
- **The email has no health details:** no question, no medicine, no condition. It says that the patient may
  need help, to call or check on them, and to call 911 if it looks like an emergency.
- **Each alert is recorded** in `AlertEvent` (time, tier, aide, sent or failed; IDs only), which is also
  how the 30-minute cooldown works. A failed send does not start the cooldown, so the next worrying
  question tries again.
- **The settings are per aide** in `AideAlertSetting`: no row means off, a row is two switches (emergency,
  default on once chosen; care team, default off), and it is deleted when the aide is revoked, so an aide
  invited again starts with alerts off. `PUT /patients/{id}/access/{user_id}/alerts` sets them.
- **A test message.** `POST /patients/{id}/access/{user_id}/test-alert` sends the aide a clearly marked
  test (nothing is wrong, no health details), at most once every 5 minutes, so the patient knows alerts
  will arrive. It never uses up the real alert cooldown.
- **What counts as a Tier 2 alert** (`app/alerts/policy.py`): a keyword-rule Tier 2, or a Tier 2 that at
  least one classifier run really gave. The gate counts a failed run as Tier 2, so those are subtracted:
  all three runs failing sends nothing. An emergency alerts whenever the reply is the 911 text, including
  one the model itself gave, and whether or not the papers are confirmed.
- **Sent through SMTP from a dedicated sender account,** configured in `.env` (`SMTP_HOST`, `SMTP_PORT`,
  `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_FROM`). With no settings, alerts are written to a file for
  development. The provider (a free Gmail account with an app password for the demo) is a team decision,
  and a real service would be needed beyond a demo.

## Alternatives considered

- **A row in `PatientAccess` for a pending invite.** It needs a user, and an invited person may not have
  signed in yet.
- **Alerting the aide first, or in parallel with showing the patient the 911 text.** Rejected: nothing may
  delay the patient's own reply.
- **Alerting on every Tier 2.** It would cause alarm fatigue, which is why it is optional.
- **Sending email from the patient's own Google account.** It needs a sensitive Google permission and goes
  against identity-only sign-in (ADR-0021).

## Consequences

- **The patient's reply is first.** The alert is queued after the reply is built, on the bounded job queue
  (ADR-0058). A full queue, a broken mailer or any error skips the alert and changes nothing the patient
  sees (all tested).

- **Limits found in review** (`docs/decisions/` has no separate file): the aide's email stays in the
  `Invite` table until the cleanup job exists (group A); two accepts at the same moment could produce one
  500; there is no per-patient limit on how fast invites are made, which matters once email is sent; the
  screens must never show an aide their own patient instead of the invited one (the sign-in page picks the
  user's own patient first today).
- **Matching is exact.** An invitation to `name+tag@gmail.com`, or with different dots, will not match the
  address Google reports, so the invite screen must tell the owner to use the exact address the aide signs
  in with.
- **Sending health-related alerts by email** is a privacy trade-off. The email carries no health details,
  and the patient decides who is told.
- The screens, the alert settings, the mailer and the alert itself are separate changes.

## Update 2026-12-01

Two of the limits listed under Consequences are fixed. Accepting an invite now claims it with one
conditional update (`status = PENDING` to `ACCEPTED`); of two accepts at the same moment exactly one
wins and the other gets a 409 ("This invitation was just used or cancelled"), never a 500, and the
database's unique row on access stays as the last check. Invite creation is also limited per patient:
at most `max_open_invites_per_patient` (10) invitations open at once and `max_invites_per_day` (20)
created in any 24 hours, counting cancelled and expired ones for the daily figure. Over either limit
the request is refused with a 429 and a plain sentence, nothing is created, and the refusal is
recorded as a `DENIED` access event with IDs only. `max_aides_per_patient` still applies first; while
it is 5 the open-invite limit of 10 cannot be reached, so the daily limit is the one that stops
cancel-and-reinvite loops.
