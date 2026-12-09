"""Importer for verified NIRF ranking, placement percentage, and median salary metrics."""

import json
import os
import re
from typing import Any, Dict, List, Optional
from pypdf import PdfReader
from sqlalchemy.orm import Session
from ..core.database import SessionLocal
from ..models import College

DEFAULT_METRICS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
    "nirf_placement_metrics.json",
)


def extract_nirf_ug_metrics_from_pdf(pdf_path: str) -> List[Dict[str, Any]]:
    """
    Parse UG [4 Years Program(s)] placement & median salary rows from an official NIRF PDF.
    Returns one dict per academic year found inside the Placement & Higher Studies table.
    """
    reader = PdfReader(pdf_path)
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    start_idx = full_text.find("UG [4 Years Program(s)]: Placement & higher studies")
    if start_idx == -1:
        start_idx = full_text.find("Placement & Higher Studies")
    if start_idx == -1:
        return []

    end_idx = full_text.find("PG [2 Year", start_idx)
    section = full_text[start_idx:end_idx] if end_idx != -1 else full_text[start_idx : start_idx + 2500]
    normalized = re.sub(r"\s+", " ", section)

    pattern = re.compile(
        r"(\d{4}-\d{2})\s+\d+\s+\d+\s+\d{4}-\d{2}\s+\d+\s+(\d{4}-\d{2})\s+(\d+)\s+(\d+)\s+(\d+)\s*\("
    )
    rows: List[Dict[str, Any]] = []
    for match in pattern.finditer(normalized):
        grad_year = match.group(2)
        graduating = int(match.group(3))
        placed = int(match.group(4))
        salary_inr = int(match.group(5))
        placement_rate = round((placed / graduating) * 100.0, 1) if graduating > 0 else None
        rows.append(
            {
                "academic_year": grad_year,
                "graduating_count": graduating,
                "placed_count": placed,
                "placement_rate": placement_rate,
                "median_salary": round(salary_inr / 100000.0, 2),
                "median_salary_inr": salary_inr,
            }
        )
    return rows


def load_nirf_metrics_file(json_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Load curated official NIRF placement & median salary records from JSON."""
    path = json_path or DEFAULT_METRICS_PATH
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else []


def sync_nirf_metrics(
    db: Session,
    json_path: Optional[str] = None,
    overwrite: bool = False,
) -> Dict[str, int]:
    """
    Idempotently sync verified NIRF rank, placement_rate, and median_salary into colleges table.
    When overwrite is False, only fills missing values or brings differing curated values up to date.
    """
    records = load_nirf_metrics_file(json_path)
    if not records:
        return {"total_records": 0, "updated": 0, "skipped": 0}

    updated = 0
    skipped = 0
    for rec in records:
        code = (rec.get("college_code") or "").strip().upper()
        if not code:
            skipped += 1
            continue
        college = db.query(College).filter_by(college_code=code).first()
        if not college:
            skipped += 1
            continue

        changed = False
        nirf_rank = rec.get("nirf_rank")
        placement_rate = rec.get("placement_rate")
        median_salary = rec.get("median_salary")

        if nirf_rank is not None and (overwrite or college.nirf_rank != int(nirf_rank)):
            college.nirf_rank = int(nirf_rank)
            changed = True
        if placement_rate is not None and (overwrite or college.placement_rate != float(placement_rate)):
            college.placement_rate = float(placement_rate)
            changed = True
        if median_salary is not None and (overwrite or college.median_salary != float(median_salary)):
            college.median_salary = float(median_salary)
            changed = True

        if changed:
            updated += 1
        else:
            skipped += 1

    if updated > 0:
        db.commit()

    return {"total_records": len(records), "updated": updated, "skipped": skipped}


if __name__ == "__main__":
    session = SessionLocal()
    try:
        summary = sync_nirf_metrics(session, overwrite=True)
        print(f"NIRF placement sync complete: {summary}")
    finally:
        session.close()
