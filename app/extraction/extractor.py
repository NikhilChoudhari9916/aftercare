from app.config import Settings
from app.extraction.schema import ExtractedProfile, ExtractionResult, to_profile
from app.ingestion.pdf_reader import PdfPage
from app.llm import LLM
from app.prompts import load_prompt


def build_document_text(pages: list[PdfPage]) -> str:
    return "\n\n".join(f"[Page {page.number}]\n{page.text.strip()}" for page in pages)


def extract_profile(
    llm: LLM, settings: Settings, pages: list[PdfPage], feedback: str | None = None
) -> ExtractedProfile:
    """One model call that turns the document text into the structured profile."""
    user = build_document_text(pages)
    if feedback:
        user += f"\n\n---\nCorrection needed: {feedback}"
    result = llm.extract(
        model=settings.model_main,
        system=load_prompt(f"extraction_system_prompt_{settings.extraction_prompt_version}.txt"),
        user=user,
        schema=ExtractionResult,
        max_tokens=8192,
        effort="medium",
    )
    return to_profile(result)
