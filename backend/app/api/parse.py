"""Phase 1 PDF parsing endpoint for testing hybrid PyMuPDF extraction."""

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.parser.pdf_parser import parse_pdf_bytes
from app.schemas.contract import ParsedDocument

router = APIRouter(prefix="/api/v1", tags=["parsing"])


@router.post("/parse", response_model=ParsedDocument)
async def parse_contract_pdf(file: UploadFile = File(...)) -> ParsedDocument:
    """Parse an uploaded PDF and return text blocks, tables, bboxes, and fallback flags."""
    filename = file.filename or "uploaded.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    try:
        return parse_pdf_bytes(pdf_bytes=pdf_bytes, filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse PDF: {exc}") from exc
