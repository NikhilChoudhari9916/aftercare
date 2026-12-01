"""The line a Tier 2 reply starts with: who to call, with their number, from the patient's papers.

CLAUDE.md section 5: a "needs the care team soon" reply leads with the care team's name and phone
number from the confirmed profile. Every reply that code writes uses this one function, so no
fixed reply can drop the number. Only a profile with no contact that has a phone gets the generic
line.
"""

from app.extraction.schema import ExtractedContact
from app.safety.messages import care_team_line
from app.summary.profile import ConfirmedProfile


def care_contact(profile: ConfirmedProfile) -> ExtractedContact | None:
    """The care team contact to lead with: one with a phone, and not the pharmacist if possible."""
    with_phone = [contact for contact in profile.care_team if contact.phone]
    for contact in with_phone:
        if "pharmac" not in contact.name.casefold():
            return contact
    return with_phone[0] if with_phone else None


def care_team_lead(profile: ConfirmedProfile) -> str:
    contact = care_contact(profile)
    if contact is None:
        return care_team_line(None, None)
    return care_team_line(contact.name, contact.phone, contact.hours)
