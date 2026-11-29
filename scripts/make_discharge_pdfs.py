"""Builds the three synthetic discharge PDFs that test other paper layouts.

    python scripts/make_discharge_pdfs.py

Each PDF is invented: no real patient, hospital or clinician, and no wording is taken from any
outside template. They differ in layout on purpose, because the app has only been tried on
Patient 1's table-style after-visit summary (data/synthetic/patient1_discharge_summary.pdf):

- Patient 2: a narrative discharge summary, with the medicines written as sentences.
- Patient 3: a bullet-list summary with no New/Changed labels and one conflicting drug.
- Patient 4: a messy summary with abbreviations, billing codes, dates that disagree, and
  warnings with no phone number.

The answer for each is in tests/eval/extraction_keys/. PyMuPDF writes the HTML to PDF, so there
is no new dependency.
"""

import sys
from pathlib import Path

import pymupdf

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "synthetic"
BANNER = (
    "SYNTHETIC SAMPLE FOR SOFTWARE TESTING. NOT A REAL PATIENT, HOSPITAL, OR CLINICIAN. "
    "NOT MEDICAL ADVICE."
)
CSS = """
body { font-family: sans-serif; font-size: 10pt; line-height: 1.3; }
h1 { font-size: 16pt; margin-bottom: 2pt; }
h2 { font-size: 12pt; margin-top: 10pt; margin-bottom: 2pt; }
p { margin-top: 2pt; margin-bottom: 4pt; }
li { margin-bottom: 2pt; }
table { border-collapse: collapse; }
td, th { border: 1px solid #555; padding: 3pt; vertical-align: top; }
.small { font-size: 8pt; }
"""

PAGE = pymupdf.paper_rect("letter")
BODY = PAGE + (54, 84, -54, -54)  # left, top (room for the header), right, bottom
HEADER = pymupdf.Rect(54, 24, PAGE.width - 54, 80)


def build_pdf(name: str, header_lines: list[str], html: str, out_dir: Path = OUT_DIR) -> Path:
    """Write `html` to <out_dir>/<name>, one PDF page for each <!--PAGE--> part.

    Pages are split by hand because a CSS page break at the top of a page loops forever in
    PyMuPDF's HTML writer. A part that does not fit on one page is an error, not a silent cut.
    """
    parts = html.split("<!--PAGE-->")
    path = out_dir / name
    writer = pymupdf.DocumentWriter(str(path))
    for number, part in enumerate(parts, start=1):
        device = writer.begin_page(PAGE)
        story = pymupdf.Story(html=part, user_css=CSS)
        more, _ = story.place(BODY)
        if more:
            raise ValueError(f"{name}: page {number} has more text than fits on one page")
        story.draw(device)
        lines = "".join(f"<p>{line}</p>" for line in header_lines)
        header = pymupdf.Story(
            html=f"{lines}<p class='small'>{BANNER} Page {number} of {len(parts)}</p>",
            user_css=CSS + "p { margin: 0; }",
        )
        header.place(HEADER)
        header.draw(device)
        writer.end_page()
    writer.close()
    return path


# --- Patient 2: a narrative discharge summary (the medicines are written as sentences) ---

PATIENT2 = """
<h1>Discharge Summary</h1>
<p><b>Orthopedic Surgery Service</b>. Lakeshore Medical Center.</p>

<h2>Reason for admission</h2>
<p>Mr. Singh is a 58-year-old man with right knee osteoarthritis and type 2 diabetes who was
admitted on October 11, 2026 for an elective right total knee replacement. He has no known drug
allergies.</p>

<h2>Hospital course</h2>
<p>Surgery was done on October 11 under spinal anesthesia without complications. His pain was
controlled with oral oxycodone and acetaminophen. He worked with physical therapy on day 1 and
walked 150 feet with a walker on day 2. Blood sugars stayed between 110 and 180 mg/dL on his home
metformin. The incision is clean and dry with staples in place. He was discharged home with his
wife on October 14, 2026.</p>

<h2>Medicines at discharge</h2>
<p>Start rivaroxaban (Xarelto) 10 mg by mouth once a day in the evening for 12 days, with the last
dose on October 26, 2026, to help prevent blood clots after surgery. Take oxycodone (Roxicodone)
5 mg, one tablet by mouth every 6 hours only as needed for severe pain. Take acetaminophen
(Tylenol) 500 mg, two tablets (1,000 mg) every 8 hours, and do not take more than 3,000 mg in 24
hours. Take docusate sodium (Colace) 100 mg, one capsule twice a day while taking oxycodone, to
prevent constipation. Continue metformin (Glucophage) 500 mg, one tablet twice a day with
breakfast and dinner. Stop meloxicam (Mobic) 15 mg while taking rivaroxaban, because the two
together raise the risk of bleeding.</p>
<p>Rivaroxaban, oxycodone, acetaminophen and docusate are new medicines for him. Metformin is
unchanged.</p>

<h2>Instructions</h2>
<p>He should not take ibuprofen (Advil, Motrin), naproxen (Aleve) or aspirin while on
rivaroxaban unless his surgeon says so. He should not drive or drink alcohol while taking
oxycodone. He should drink plenty of fluids and eat high-fiber foods while taking oxycodone. He
should walk with a walker until his physical therapist says otherwise. Keep the dressing clean,
dry and covered for 5 days after surgery, and shower only after day 5.</p>

<!--PAGE--><h2>When to call</h2>
<p>He should call the orthopedic nurse line at (555) 010-0233 (weekdays 8 a.m. to 5 p.m.) or, after
hours, (555) 010-0288 for a fever over 101&deg;F (38.3&deg;C), redness, warmth or drainage at the
incision, new or increasing swelling, pain or warmth in either calf, unusual bruising, nosebleeds
or bleeding gums, or no bowel movement for 3 days. He should call 911 for chest pain or sudden
shortness of breath, coughing up blood, signs of a stroke, or bleeding that will not stop.</p>

<h2>Follow-up</h2>
<p>Physical therapy begins October 16, 2026, three times a week. He will be seen by Dr. K. Osei on
October 28, 2026 at 9:00 a.m. for a wound check and staple removal. He should see his primary care
provider within 2 weeks of discharge.</p>
<p>Electronically signed by K. Osei, MD, 10/14/2026.</p>
"""

# --- Patient 3: a bullet-list summary with no New/Changed labels and one conflicting drug ---

PATIENT3 = """
<h1>Discharge Summary</h1>
<p><b>Cardiology Service</b>. Harborview Medical Center.</p>
<ul>
<li>Admitted: 10/15/2026</li>
<li>Discharged: 10/20/2026, home</li>
<li>Allergies: NKDA</li>
</ul>

<h2>Diagnosis</h2>
<ul>
<li>Acute heart failure with fluid in the lungs</li>
<li>High blood pressure</li>
</ul>

<h2>Hospital Course</h2>
<ul>
<li>The patient was admitted with shortness of breath and leg swelling.</li>
<li>Blood pressure was high on day 1, so the patient was placed on Prinivil 10 mg daily.</li>
<li>On day 3 kidney tests worsened and lisinopril was discontinued.</li>
<li>Fluid was removed with furosemide.</li>
</ul>

<h2>Discharge Medications</h2>
<ul>
<li>Furosemide 40 mg once daily in the morning</li>
<li>Carvedilol 6.25 mg twice daily with food (new)</li>
<li>Atorvastatin 20 mg once daily at bedtime</li>
<li>No other medicines are listed.</li>
</ul>

<h2>Diet</h2>
<ul><li>Sodium under 2,000 mg a day</li></ul>

<h2>Precautions</h2>
<ul><li>Kidney function worsened during this stay: avoid ibuprofen and naproxen.</li></ul>

<h2>Followup</h2>
<ul><li>See the cardiology clinic in 1 week.</li></ul>

<h2>When to call</h2>
<ul>
<li>Call the cardiology nurse line, (555) 010-0311 (weekdays 8 a.m. to 5 p.m.), for weight gain
of more than 3 pounds in two days.</li>
<li>Call the cardiology nurse line for more swelling in the legs or feet.</li>
<li>Call the cardiology nurse line for needing more pillows to breathe at night.</li>
</ul>

<h2>Emergencies</h2>
<ul>
<li>Call 911 for chest pain, severe shortness of breath, or fainting.</li>
</ul>
"""

# --- Patient 4: messy (abbreviations, billing codes, dates that disagree, no crisis number) ---

PATIENT4 = """
<h1>DISCHARGE SUMMARY / D/C INSTRUCTIONS</h1>
<p><b>Pulmonary Service</b>. Bayfront Regional Medical Center.</p>
<p>Adm: 10/02/2026 &nbsp; D/C: 10/09/2026 &nbsp; Disp: home w/ spouse &nbsp; Code: full</p>

<h2>Dx</h2>
<p>COPD w/ acute exacerbation (J44.1); HTN (I10); hyperlipidemia (E78.5); depression, stable
(F32.A).</p>

<p>Alerts: fall risk (uses walker); CKD stage 3, avoid NSAIDs.</p>

<h2>Hospital course</h2>
<p>Pt p/w 3d worsening SOB, productive cough, wheeze. SpO2 88% RA on arrival, 94% on 2L NC. CXR: no
consolidation. Tx w/ nebs, IV methylpred x3d, azithro. Weaned to RA by HD4; SpO2 93% RA at rest at
D/C. Pneumococcal vaccine given 10/05/2025. Sputum cx pending at D/C.</p>

<h2>Billing / coding (not for patient use)</h2>
<p>ICD-10: J44.1, I10, E78.5, F32.A &nbsp; CPT: 94640, 99223 &nbsp; DRG 191 &nbsp; Payer: SYNTHETIC
HEALTH PLAN</p>

<h2>D/C Meds</h2>
<ul>
<li>Prednisone 40 mg PO daily x 5 more days</li>
<li>Azithromycin 250 mg PO daily x 3 more days</li>
<li>Albuterol HFA 90 mcg, 2 puffs q4h PRN wheeze/SOB</li>
<li>Tiotropium 18 mcg inh daily</li>
<li>Atorvastatin 40 mg PO QHS</li>
<li>Lisinopril 10 mg PO daily - HOLD until seen by PCP</li>
</ul>

<h2>Instructions</h2>
<p>Return to ED or seek immediate medical attention for worsening SOB, chest pain, fever &gt;
101 F, or SpO2 &lt; 90% if checking at home. Contact crisis line right away if thoughts of
self-harm return (hx depression). 2 g Na diet. Pursed-lip breathing prn. No smoking.</p>

<!--PAGE--><h2>F/U</h2>
<ul>
<li>Pulm clinic, Dr. A. Reyes, 03/18/2026 @ 1400 (post-hospital f/u, PFTs)</li>
<li>PCP Dr. L. Brandt within 1 wk - pt to call to schedule</li>
<li>Sputum cx pending at D/C - clinic will call w/ results</li>
</ul>

<h2>Contacts</h2>
<p>Pulmonary clinic (555) 010-0377, M-F 0800-1700. PCP office (555) 010-0361. After hours: hospital
operator (555) 010-0100.</p>
<p class="small">Dictated 10/09/2026. Signed: A. Reyes, MD. cc: PCP.</p>
"""

DOCUMENTS = {
    "patient2_discharge_summary.pdf": (
        [
            "<b>SINGH, RAVI</b> &nbsp; MRN SYN-007731 &nbsp; DOB 04/22/1968",
            "Discharge date: 10/14/2026",
        ],
        PATIENT2,
    ),
    "patient3_discharge_summary.pdf": (
        [
            "<b>KOVACS, HELEN</b> &nbsp; MRN SYN-009318 &nbsp; DOB 02/09/1955",
            "Discharge date: 10/20/2026",
        ],
        PATIENT3,
    ),
    "patient4_discharge_summary.pdf": (
        [
            "<b>TORRES, MARIA</b> &nbsp; MRN SYN-012958 &nbsp; DOB 06/30/1958",
            "D/C date: 10/09/2026",
        ],
        PATIENT4,
    ),
}


def main() -> None:
    for name, (header_lines, html) in DOCUMENTS.items():
        path = build_pdf(name, header_lines, html)
        sys.stdout.write(f"wrote {path.relative_to(OUT_DIR.parent.parent)}\n")


if __name__ == "__main__":
    main()
