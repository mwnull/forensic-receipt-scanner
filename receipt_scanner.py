#!/usr/bin/env python3
"""
receipt_scanner.py — Shared forensic module for receipt images.

Provides functions reused by receipt_scanner.py (standalone) and
batch_scanner.py.  No hardcoded image paths and no main().
"""

import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

API_KEY = os.environ.get("OPENROUTER_API_KEY")
if not API_KEY:
    print("ERROR: Set the OPENROUTER_API_KEY environment variable.", file=sys.stderr)
    sys.exit(1)

BASE_URL = "https://openrouter.ai/api/v1"
MODEL = "openai/gpt-4o-mini"

PROMPT = (
    "You are a receipt analysis assistant.\n\n"
    "First, carefully read the receipt in the file (image or PDF) and produce a "
    "free-form analysis covering:\n"
    "- Every line item with its price, the sum of items, the SUBTOTAL, the "
    "TAX, and the TOTAL, plus whether the math is consistent.\n"
    "- Font inconsistencies: mixed fonts, mismatched typefaces, or misaligned "
    "text that would not appear on a real receipt.\n"
    "- Noise artifacts: perfectly flat / uniform backgrounds that lack "
    "natural scanner noise, painted-looking text (blurry or overly smooth "
    "edges), or other artifacts that suggest the file was generated rather "
    "than scanned.\n"
    "Report your conclusion on whether the document is a genuine scanned receipt "
    "or AI-generated. If you identify any specific area that looks fake (e.g., "
    "a tampered TOTAL line, a suspicious font region, or an artifact area), "
    "note its approximate location.\n\n"
    "Then, on a separate line, output a JSON object (with no extra commentary "
    "inside the JSON). Use this exact structure:\n"
    'MATH_JSON: {"items": [...], "subtotal": ..., "tax": ..., "total": ..., '
    '"risk_score": <1-100>, "evidence_region": [<x>, <y>, <width>, <height>]}\n'
    'The "items" array should contain every line-item price as a number. The '
    '"subtotal" is the receipt\'s printed subtotal, "tax" is the tax amount, '
    'and "total" is the final total. If the receipt doesn\'t have one of these '
    "fields, use null.\n"
    '"risk_score" is an integer from 1 (completely genuine) to 100 (certain '
    "fraud). Base it on all signals: math errors, metadata alerts, font "
    "inconsistencies, and noise artifacts.\n"
    '"evidence_region" is a bounding box [x, y, width, height] in approximate '
    "pixel coordinates pointing to the most suspicious area. If no specific "
    "region stands out, use [0, 0, 0, 0].\n\n"
    "Format your answer clearly."
)

PAYSTUB_PROMPT = (
    "You are a paystub analysis assistant.\n\n"
    "Carefully read the paystub in the image and produce a free-form analysis "
    "covering:\n"
    "- Gross Pay, all Deductions (taxes, insurance, retirement, etc.), and Net "
    "Pay. Check that Gross Pay minus total Deductions equals Net Pay.\n"
    "- Year-To-Date (YTD) amounts for each field. Check whether the YTD values "
    "are consistent with the current pay period amounts (YTD should be "
    "approximately period_amount * number_of_periods, or match the running "
    "total shown on the document).\n"
    "- Font inconsistencies: mixed fonts, mismatched typefaces, or misaligned "
    "text that would not appear on a genuine paystub.\n"
    "- Noise artifacts: perfectly flat / uniform backgrounds, painted-looking "
    "text (blurry or overly smooth edges), or other artifacts suggesting the "
    "file was generated rather than scanned.\n"
    "Report your conclusion on whether the paystub is genuine or fraudulent. "
    "If you identify any specific area that looks fake (e.g., a tampered Net "
    "Pay line, a suspicious YTD number, or an artifact area), note its "
    "approximate location.\n\n"
    "Then, on a separate line, output a JSON object (with no extra commentary "
    "inside the JSON). Use this exact structure:\n"
    'MATH_JSON: {"gross_pay": ..., "deductions": [...], "total_deductions": ..., '
    '"net_pay": ..., "ytd_gross": ..., "ytd_net": ..., '
    '"risk_score": <1-100>, "evidence_region": [<x>, <y>, <width>, <height>]}\n'
    '"gross_pay" is the gross pay amount, "deductions" is an array of each '
    'deduction amount, "total_deductions" is the sum of deductions, '
    '"net_pay" is the net pay, "ytd_gross" is the YTD gross pay, and "ytd_net" '
    "is the YTD net pay. Use null for any missing field.\n"
    '"risk_score" is an integer from 1 (completely genuine) to 100 (certain '
    "fraud). Base it on all signals: math errors, metadata alerts, font "
    "inconsistencies, and noise artifacts.\n"
    '"evidence_region" is a bounding box [x, y, width, height] in approximate '
    "pixel coordinates pointing to the most suspicious area. If no specific "
    "region stands out, use [0, 0, 0, 0].\n\n"
    "Format your answer clearly."
)


def detect_document_type(filename: str) -> str:
    """Determine whether the file is a 'Receipt' or 'Paystub' based on its name."""
    lower = filename.lower()
    if "paystub" in lower:
        return "Paystub"
    return "Receipt"


def _make_pdf_text_prompt(receipt_text: str, prompt_variant: str) -> str:
    """Build the PDF text prompt for either 'Receipt' or 'Paystub' doc type."""
    if prompt_variant == "Receipt":
        return (
            "You are a receipt analysis assistant.\n\n"
            "Below is the *extracted text content* of a PDF receipt (not an image). "
            "Analyze the text as a receipt:\n"
            "- List every line item with its price, the sum of items, the SUBTOTAL, "
            "the TAX, and the TOTAL, plus whether the math is consistent.\n"
            "- Note that visual inspection (fonts, noise artifacts) is not possible "
            "from plain text alone, but report any suspicious formatting you notice "
            "in the text (e.g., inconsistent number formatting, odd spacing, "
            "misaligned columns).\n"
            "Report your conclusion on whether the receipt appears genuine or "
            "tampered with.\n\n"
            f"--- Receipt text ---\n{receipt_text}\n"
            "--- End of receipt text ---\n\n"
            "Then, on a separate line, output a JSON object (with no extra commentary "
            "inside the JSON). Use this exact structure:\n"
            'MATH_JSON: {"items": [...], "subtotal": ..., "tax": ..., "total": ..., '
            '"risk_score": <1-100>, "evidence_region": [<x>, <y>, <width>, <height>]}\n'
            'The "items" array should contain every line-item price as a number. The '
            '"subtotal" is the receipt\'s printed subtotal, "tax" is the tax amount, '
            'and "total" is the final total. If the receipt doesn\'t have one of these '
            "fields, use null.\n"
            '"risk_score" is an integer from 1 (completely genuine) to 100 (certain '
            "fraud). Base it on all signals: math errors, metadata alerts, and any "
            "suspicious formatting.\n"
            '"evidence_region" is a bounding box [x, y, width, height] in approximate '
            "pixel coordinates pointing to the most suspicious area. If no specific "
            "region stands out, use [0, 0, 0, 0].\n\n"
            "Format your answer clearly."
        )
    else:  # Paystub
        return (
            "You are a paystub analysis assistant.\n\n"
            "Below is the *extracted text content* of a PDF paystub (not an image). "
            "Analyze the text as a paystub:\n"
            "- Gross Pay, all Deductions, and Net Pay. Check that Gross Pay minus "
            "total Deductions equals Net Pay.\n"
            "- Year-To-Date (YTD) amounts. Check whether YTD values are consistent "
            "with the current pay period amounts.\n"
            "- Note that visual inspection (fonts, noise artifacts) is not possible "
            "from plain text alone, but report any suspicious formatting you notice "
            "in the text (e.g., inconsistent number formatting, odd spacing, "
            "misaligned columns).\n"
            "Report your conclusion on whether the paystub appears genuine or "
            "tampered with.\n\n"
            f"--- Paystub text ---\n{receipt_text}\n"
            "--- End of paystub text ---\n\n"
            "Then, on a separate line, output a JSON object (with no extra commentary "
            "inside the JSON). Use this exact structure:\n"
            'MATH_JSON: {"gross_pay": ..., "deductions": [...], '
            '"total_deductions": ..., "net_pay": ..., '
            '"ytd_gross": ..., "ytd_net": ..., '
            '"risk_score": <1-100>, "evidence_region": [<x>, <y>, <width>, <height>]}\n'
            '"gross_pay" is the gross pay amount, "deductions" is an array of each '
            'deduction amount, "total_deductions" is the sum of deductions, '
            '"net_pay" is the net pay, "ytd_gross" is the YTD gross pay, and '
            '"ytd_net" is the YTD net pay. Use null for any missing field.\n'
            '"risk_score" is an integer from 1 (completely genuine) to 100 (certain '
            "fraud). Base it on all signals: math errors, metadata alerts, and any "
            "suspicious formatting.\n"
            '"evidence_region" is a bounding box [x, y, width, height] in approximate '
            "pixel coordinates pointing to the most suspicious area. If no specific "
            "region stands out, use [0, 0, 0, 0].\n\n"
            "Format your answer clearly."
        )


def encode_image(path: Path) -> str:
    """Return the base64-encoded data URL of the file at *path*."""
    import base64

    suffix = path.suffix.lower()
    mime = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "pdf": "application/pdf",
    }.get(suffix.lstrip("."), "image/png")
    data = path.read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def check_exif(path: Path) -> str | None:
    """Check EXIF metadata for signs of AI generation or editing.

    Returns an alert string if suspicious metadata is found, otherwise None.
    """
    try:
        from PIL import Image

        img = Image.open(path)
        exif = img.getexif()
    except Exception:
        return ("ALERT: Suspicious metadata (likely AI-generated or edited)"
                " — could not read EXIF data")

    if not exif:
        return ("ALERT: Suspicious metadata (likely AI-generated or edited)"
                " — no EXIF data found")

    try:
        # Tag 0x0131 = Software
        software = exif.get(0x0131)
        if software:
            s = str(software).lower()
            if "photoshop" in s or "midjourney" in s:
                return (
                    f"ALERT: Suspicious metadata (likely AI-generated or edited)"
                    f" — Software tag contains '{software}'"
                )
    except Exception:
        pass

    return None


def check_pdf_metadata(pdf_path: Path) -> str | None:
    """Check PDF metadata (Producer / Creator) for signs of AI generation or editing.

    Returns an alert string if suspicious metadata is found, otherwise None.
    """
    try:
        from PyPDF2 import PdfReader

        reader = PdfReader(str(pdf_path))
        meta = reader.metadata
    except Exception:
        return ("ALERT: Suspicious metadata — could not read PDF metadata")

    if meta is None:
        return ("ALERT: Suspicious metadata — no PDF metadata found")

    suspicious_keywords = {"photoshop", "canva", "word", "preview"}
    for tag, label in [("/Producer", "Producer"), ("/Creator", "Creator")]:
        value = meta.get(tag)
        if value:
            s = str(value).lower()
            for kw in suspicious_keywords:
                if kw in s:
                    return (
                        f"ALERT: Suspicious metadata — {label} tag contains"
                        f" '{value}'"
                    )

    return None


def check_hidden_text(pdf_path: Path) -> str | None:
    """Check for hidden / invisible text in a PDF.

    Looks for characters that are white (RGB 255,255,255) or font size < 5 pt.
    Returns an alert string if suspicious text is found, otherwise None.
    """
    try:
        import pdfplumber
    except Exception:
        return ("ALERT: Could not check for hidden text — pdfplumber not available")

    warnings: list[str] = []

    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                chars = page.chars  # list of char dicts
                for c in chars:
                    # Check font size
                    font_size = c.get("fontsize", 0) or c.get("size", 0)
                    if font_size > 0 and font_size < 5:
                        warnings.append(
                            f"Page {page_no}: tiny font ({font_size} pt)"
                        )
                        break  # one warning per page is enough

                    # Check colour — nonstroking_color (fill) can be a tuple
                    color = c.get("nonstroking_color") or c.get("color")
                    if color and color == (255, 255, 255):
                        warnings.append(
                            f"Page {page_no}: white (invisible) text detected"
                        )
                        break
    except Exception:
        return None

    if warnings:
        return "ALERT: Suspicious text — " + "; ".join(warnings)

    return None


def check_math(analysis: str, doc_type: str = "Receipt") -> bool:
    """Extract MATH_JSON from the AI response and verify the arithmetic.

    For Receipts: checks items sum vs total, and subtotal + tax == total.
    For Paystubs: checks gross_pay - total_deductions == net_pay.
    Returns True if the math is consistent, False otherwise.
    """
    data = _parse_math_json(analysis)
    if data is None:
        return False

    if doc_type == "Paystub":
        gross = data.get("gross_pay")
        total_ded = data.get("total_deductions")
        net = data.get("net_pay")
        if gross is not None and total_ded is not None and net is not None:
            if abs(gross - total_ded - net) > 0.01:
                return False
        # If we have deductions array but no pre-computed total, sum them
        deductions = data.get("deductions")
        if total_ded is None and deductions:
            total_ded = round(sum(deductions), 2)
            if net is not None and gross is not None:
                if abs(gross - total_ded - net) > 0.01:
                    return False
        # If we can't verify any paystub math, fall through — not a failure
        # (the AI may have set fields to null if the document is unreadable)
        return True

    # ── Receipt checks ──────────────────────────────────────────────────
    items = data.get("items")
    subtotal = data.get("subtotal")
    tax = data.get("tax")
    total = data.get("total")

    # If we can't verify, treat as failure
    if total is None:
        return False

    # Check items sum vs total
    if items:
        calculated_sum = round(sum(items), 2)
        if abs(calculated_sum - total) > 0.01:
            return False

    # Check subtotal + tax == total
    if subtotal is not None and tax is not None:
        if abs(subtotal + tax - total) > 0.01:
            return False

    return True


def _parse_math_json(analysis: str) -> dict | None:
    """Extract the parsed MATH_JSON dict from the AI response.

    Returns a dict (or None on failure).
    """
    m = re.search(r"MATH_JSON:\s*(\{.*?\})", analysis, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def extract_risk_score(analysis: str) -> int:
    """Extract the risk_score (1-100) from the AI response. Returns 50 if missing."""
    data = _parse_math_json(analysis)
    if data is None:
        return 50
    score = data.get("risk_score")
    if isinstance(score, (int, float)):
        return max(1, min(100, int(score)))
    return 50


def extract_evidence_region(analysis: str) -> str:
    """Extract the evidence_region bounding box as a string. Returns '0,0,0,0' if missing."""
    data = _parse_math_json(analysis)
    if data is None:
        return "0,0,0,0"
    region = data.get("evidence_region")
    if isinstance(region, list) and len(region) == 4:
        return ",".join(str(int(v)) for v in region)
    return "0,0,0,0"


def generate_phash(path: Path) -> str:
    """Generate a perceptual hash string for an image or PDF.

    For images: uses imagehash.phash directly on the PIL Image.
    For PDFs:   converts the first page to a PIL Image via pdf2image, then hashes.
    Returns the hex hash string, or an empty string on failure.
    """
    try:
        import imagehash
        from PIL import Image
    except Exception:
        return ""

    is_pdf = path.suffix.lower() == ".pdf"

    try:
        if is_pdf:
            from pdf2image import convert_from_path

            pages = convert_from_path(str(path), first_page=1, last_page=1)
            if not pages:
                return ""
            pil_img = pages[0]
        else:
            pil_img = Image.open(path)

        ph = imagehash.phash(pil_img)
        return str(ph)
    except Exception:
        return ""


def analyze_image(path: Path) -> dict:
    """Run the full forensic pipeline on one receipt file (image or PDF).

    For images: checks EXIF metadata.
    For PDFs:   checks PDF Producer/Creator metadata and hidden/invisible text.

    Both paths send the file to OpenRouter for math and visual analysis.

    Returns a dict with keys:
      filename, math_match, metadata_alert, risk_level, ai_analysis,
      scan_id, timestamp_utc, risk_score, evidence_region, image_hash
    """
    scan_id = str(uuid.uuid4())
    timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc_type = detect_document_type(path.name)

    result = {
        "filename": path.name,
        "document_type": doc_type,
        "scan_id": scan_id,
        "timestamp_utc": timestamp_utc,
        "math_match": False,
        "risk_score": 50,
        "evidence_region": "0,0,0,0",
        "metadata_alert": False,
        "risk_level": "Low",
        "ai_analysis": "",
        "image_hash": "",
    }

    is_pdf = path.suffix.lower() == ".pdf"

    # ── 0. Perceptual hash ─────────────────────────────────────────────
    result["image_hash"] = generate_phash(path)

    # ── 1. Metadata / hidden-text check ─────────────────────────────────
    if is_pdf:
        pdf_alert = check_pdf_metadata(path)
        if pdf_alert:
            result["metadata_alert"] = True
        hidden_alert = check_hidden_text(path)
        if hidden_alert:
            result["metadata_alert"] = True
    else:
        exif_alert = check_exif(path)
        if exif_alert:
            result["metadata_alert"] = True

    # ── 2. AI analysis (math + visual forensics) ────────────────────────
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    if is_pdf:
        # ── PDF: extract text and send as plain text ──────────────────────
        try:
            import pdfplumber

            receipt_text = ""
            with pdfplumber.open(str(path)) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    receipt_text += page_text + "\n"
        except Exception:
            receipt_text = "[Could not extract text from PDF]"

        text_prompt = _make_pdf_text_prompt(receipt_text, doc_type)

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "user", "content": text_prompt},
            ],
            max_tokens=2000,
            temperature=0,
        )
    else:
        # ── Image: send as image_url (vision) ─────────────────────────────
        b64_image = encode_image(path)
        image_prompt = PAYSTUB_PROMPT if doc_type == "Paystub" else PROMPT

        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": image_prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": b64_image, "detail": "high"},
                        },
                    ],
                },
            ],
            max_tokens=2000,
            temperature=0,
        )

    analysis = response.choices[0].message.content
    result["ai_analysis"] = analysis
    result["usage"] = response.usage

    # ── 3. Programmatic math check & risk extraction ─────────────────────
    math_pass = check_math(analysis, doc_type)
    result["math_match"] = math_pass
    result["risk_level"] = "High" if not math_pass else "Low"
    result["risk_score"] = extract_risk_score(analysis)
    result["evidence_region"] = extract_evidence_region(analysis)

    return result