#!/usr/bin/env python3
"""
batch_scanner.py

Batch-forensics for every image and PDF in the receipts/ folder.
Runs the same checks as receipt_scanner.py against each file:
  - EXIF metadata analysis (images) or PDF metadata/hidden-text checks (PDFs)
  - AI-driven line-item math verification
  - AI-driven visual forensics (fonts, noise artifacts)
Saves a structured CSV report to flagged_receipts.csv.
Tracks perceptual hashes in a SQLite database (receipts.db) and
alerts on duplicate receipts.
"""

import csv
import sqlite3
import sys
from pathlib import Path

from receipt_scanner import analyze_image, generate_phash

RECEIPTS_DIR = Path(__file__).resolve().parent / "receipts"
CSV_PATH = Path(__file__).resolve().parent / "flagged_receipts.csv"
DB_PATH = Path(__file__).resolve().parent / "receipts.db"

# File extensions we consider valid receipts (images + PDFs)
FILE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".pdf"}


def init_db() -> sqlite3.Connection:
    """Open (or create) the SQLite database and ensure the hashes table exists."""
    conn = sqlite3.connect(str(DB_PATH))

    # Create table with new schema; migrate old schema if needed
    conn.execute(
        "CREATE TABLE IF NOT EXISTS hashes ("
        "  filename TEXT,"
        "  document_type TEXT,"
        "  hash TEXT,"
        "  scan_id TEXT,"
        "  timestamp_utc TEXT,"
        "  risk_score INTEGER,"
        "  evidence_region TEXT"
        ")"
    )

    # Migrate — add missing columns (safe to run repeatedly)
    for col in ("document_type", "scan_id", "timestamp_utc", "risk_score", "evidence_region"):
        try:
            conn.execute(f"ALTER TABLE hashes ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass
    # risk_score is INTEGER, fix type if needed (ALTER can't change type, so keep as-is)

    conn.commit()
    return conn


def hash_exists(conn: sqlite3.Connection, phash: str) -> bool:
    """Return True if *phash* is already stored in the database."""
    cursor = conn.execute("SELECT 1 FROM hashes WHERE hash = ?", (phash,))
    return cursor.fetchone() is not None


def insert_hash(conn: sqlite3.Connection, filename: str, document_type: str,
                phash: str, scan_id: str, timestamp_utc: str,
                risk_score: int, evidence_region: str) -> None:
    """Insert a new row into the hashes table with audit trail fields."""
    conn.execute(
        "INSERT INTO hashes (filename, document_type, hash, scan_id, timestamp_utc, "
        "risk_score, evidence_region) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (filename, document_type, phash, scan_id, timestamp_utc,
         risk_score, evidence_region),
    )
    conn.commit()


def sanitize_csv_field(text: str) -> str:
    """Replace newlines and trim whitespace so the field fits neatly in CSV."""
    return " ".join(text.replace("\r\n", "\n").splitlines()).strip()


def main():
    if not RECEIPTS_DIR.is_dir():
        print(f"ERROR: Receipts directory not found at {RECEIPTS_DIR}", file=sys.stderr)
        sys.exit(1)

    # Gather all receipt files
    files = sorted(
        p for p in RECEIPTS_DIR.iterdir() if p.is_file() and p.suffix.lower() in FILE_EXTS
    )
    if not files:
        print(f"No supported receipt files found in {RECEIPTS_DIR}/", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(files)} receipt file(s) in {RECEIPTS_DIR}/\n")

    # Initialise database
    db = init_db()
    print(f"Connected to database at {DB_PATH}\n")

    all_results = []
    for f in files:
        print(f"[{'─' * 50}]")
        print(f"Scanning: {f.name}")
        print(f"{'─' * 52}")

        # ── Duplicate check (before full analysis) ───────────────────────
        phash = generate_phash(f)
        if phash and hash_exists(db, phash):
            print("  ⚠ ALERT: Duplicate receipt detected!")
        # Don't insert yet — we need scan_id, risk_score, etc. from the analysis

        result = analyze_image(f)
        all_results.append(result)

        # Insert into DB after analysis (now we have scan_id, risk_score, etc.)
        if phash and not hash_exists(db, phash):
            insert_hash(
                db,
                filename=result["filename"],
                document_type=result["document_type"],
                phash=phash,
                scan_id=result["scan_id"],
                timestamp_utc=result["timestamp_utc"],
                risk_score=result["risk_score"],
                evidence_region=result["evidence_region"],
            )

        # Print a brief per-file summary
        print(f"  Doc_Type:       {result['document_type']}")
        print(f"  Scan_ID:        {result['scan_id']}")
        print(f"  Timestamp:      {result['timestamp_utc']}")
        print(f"  Math_Match:     {result['math_match']}")
        print(f"  Metadata_Alert: {result['metadata_alert']}")
        print(f"  Risk_Level:     {result['risk_level']}")
        print(f"  Risk_Score:     {result['risk_score']}/100")
        print(f"  Evidence_Box:   [{result['evidence_region']}]")
        print(f"  Image_Hash:     {phash}")
        print()

    # ── Write CSV report ──────────────────────────────────────────────────
    fieldnames = [
        "Filename", "Document_Type", "Scan_ID", "Timestamp_UTC", "Math_Match",
        "Metadata_Alert", "Risk_Level", "Risk_Score", "Evidence_Region",
        "AI_Analysis", "Image_Hash"
    ]
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in all_results:
            writer.writerow({
                "Filename": r["filename"],
                "Document_Type": r["document_type"],
                "Scan_ID": r["scan_id"],
                "Timestamp_UTC": r["timestamp_utc"],
                "Math_Match": str(r["math_match"]),
                "Metadata_Alert": str(r["metadata_alert"]),
                "Risk_Level": r["risk_level"],
                "Risk_Score": str(r["risk_score"]),
                "Evidence_Region": r["evidence_region"],
                "AI_Analysis": sanitize_csv_field(r["ai_analysis"]),
                "Image_Hash": r["image_hash"],
            })

    db.close()
    print(f"{'─' * 52}")
    print(f"Results saved to {CSV_PATH}")


if __name__ == "__main__":
    main()