"""Phase 1 PDF parsing endpoint with file-size, magic-bytes, page-count, and rate guardrails."""

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from app.config import get_settings
from app.guardrails import enforce_page_limit, enforce_rate_limit, validate_pdf_upload
from app.parser.pdf_parser import parse_pdf_bytes
from app.schemas.contract import ParsedDocument

router = APIRouter(prefix="/api/v1", tags=["parsing"])


@router.post("/parse", response_model=ParsedDocument)
async def parse_contract_pdf(
    request: Request,
    file: UploadFile = File(...),
) -> ParsedDocument:
    """Parse an uploaded PDF and return text blocks, tables, bboxes, and fallback flags."""
    settings = get_settings()
    enforce_rate_limit(request, "parse", max_requests=settings.parse_rate_limit_per_min)

    filename = file.filename or "uploaded.pdf"
    pdf_bytes = await file.read()
    validate_pdf_upload(pdf_bytes, filename, max_mb=settings.max_pdf_size_mb)

    try:
        parsed = parse_pdf_bytes(pdf_bytes=pdf_bytes, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse PDF: {exc}") from exc

    enforce_page_limit(parsed.page_count, filename, max_pages=settings.max_pdf_pages)
    return parsed
