"""Medicine-list entries from papers without a recognised table: each confirmed medicine's own
source line, found word for word, with a status only when the line states one."""

from types import SimpleNamespace

from app.tools.paper_medicines import _entries_from_source_lines

PAGE = SimpleNamespace(
    number=1,
    text=(
        "D/C meds:\n• Prednisone 40 mg PO daily x 5 more days • Albuterol HFA 90 mcg, 2 puffs "
        "q4h PRN wheeze/SOB\n• Lisinopril 10 mg PO daily - HOLD until seen by PCP"
    ),
)


def med(name: str, quote: str):
    return SimpleNamespace(name_as_written=name, source_quote=quote, source_page=1)


def test_a_bullet_list_gives_each_medicines_own_line_and_a_hold_is_paused():
    medicines = [
        med("Prednisone", "Prednisone 40 mg PO daily x 5 more days"),
        med("Albuterol HFA", "Albuterol HFA 90 mcg, 2 puffs q4h PRN wheeze/SOB"),
        med("Lisinopril", "Lisinopril 10 mg PO daily - HOLD until seen by PCP"),
    ]

    entries = _entries_from_source_lines(medicines, [PAGE], markers=[])

    assert [e.name for e in entries] == ["Prednisone", "Albuterol HFA", "Lisinopril"]
    assert entries[2].text == "Lisinopril 10 mg PO daily - HOLD until seen by PCP"
    assert entries[2].status == "PAUSED"
    assert entries[0].status is None and entries[1].status is None
    assert all(e.original_document for e in entries)


def test_a_line_not_in_the_papers_word_for_word_gives_no_entry():
    entries = _entries_from_source_lines(
        [med("Tiotropium", "Tiotropium 18 mcg inh daily")], [PAGE], markers=[]
    )

    assert entries == []


def test_a_medicine_whose_quote_is_withheld_after_an_edit_uses_its_own_line_on_the_page():
    edited = SimpleNamespace(
        name_as_written="Prednisone", other_names=[], source_quote="", source_page=1
    )

    entries = _entries_from_source_lines([edited], [PAGE], markers=[])

    assert [e.text for e in entries] == ["Prednisone 40 mg PO daily x 5 more days"]
