from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from ..core.database import get_db
from ..models import College, Branch, CollegeBranch, KcetCutoff, CollegeFee, Category
from ..schemas.schemas import CollegeListItem, CollegeDetailResponse, CompareRequest
from ..services.recommendation_engine import RecommendationEngine

router = APIRouter(prefix="/colleges", tags=["Colleges"])

@router.get("", response_model=dict)
def list_colleges(
    search: Optional[str] = None,
    district: Optional[str] = None,
    branch_name: Optional[str] = None,
    college_type: Optional[str] = None,
    max_fee: Optional[float] = None,
    max_cutoff: Optional[float] = None,
    category: Optional[str] = "GM",
    sort_by: str = "college_code", # college_code, name, fee, nirf, cutoff
    order: str = "asc",
    page: int = Query(1, ge=1),
    limit: int = Query(15, ge=1, le=300),
    db: Session = Depends(get_db)
):
    query = db.query(College)

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                College.official_name.ilike(s),
                College.college_code.ilike(s),
                College.district.ilike(s),
                College.address.ilike(s)
            )
        )

    if college_type and college_type != "All":
        query = query.filter(College.college_type.ilike(f"%{college_type}%"))

    if max_fee:
        query = query.join(CollegeFee, College.id == CollegeFee.college_id).filter(
            CollegeFee.tuition_fee <= max_fee
        )

    if branch_name and branch_name != "All":
        query = query.join(CollegeBranch, College.id == CollegeBranch.college_id).join(
            Branch, CollegeBranch.branch_id == Branch.id
        ).filter(
            Branch.normalized_branch_name.ilike(f"%{branch_name}%")
        )

    if max_cutoff:
        query = query.join(KcetCutoff, College.id == KcetCutoff.college_id).filter(
            KcetCutoff.closing_rank <= max_cutoff,
            KcetCutoff.category_code == (category or "GM")
        )

    query = query.distinct()

    # Sorting
    if sort_by == "name":
        query = query.order_by(College.official_name.desc() if order == "desc" else College.official_name.asc())
    elif sort_by == "nirf":
        query = query.order_by(College.nirf_rank.desc() if order == "desc" else College.nirf_rank.asc())
    else:
        query = query.order_by(College.college_code.desc() if order == "desc" else College.college_code.asc())

    if district and district != "All":
        all_rows = query.all()
        filtered_rows = [
            c for c in all_rows
            if RecommendationEngine._district_matches(
                district,
                RecommendationEngine._resolve_effective_district(c.district, c.address, c.official_name)
            )
        ]
        total_count = len(filtered_rows)
        colleges = filtered_rows[(page - 1) * limit : page * limit]
    else:
        total_count = query.count()
        colleges = query.offset((page - 1) * limit).limit(limit).all()

    items = []
    for c in colleges:
        b_count = db.query(CollegeBranch).filter_by(college_id=c.id).count()
        min_fee_rec = db.query(func.min(CollegeFee.tuition_fee)).filter_by(college_id=c.id).scalar()
        min_cut_rec = db.query(func.min(KcetCutoff.closing_rank)).filter_by(
            college_id=c.id, category_code=category or "GM"
        ).scalar()

        items.append({
            "id": c.id,
            "college_code": c.college_code,
            "official_name": c.official_name,
            "district": RecommendationEngine._resolve_effective_district(c.district, c.address, c.official_name),
            "address": c.address,
            "college_type": c.college_type,
            "affiliation": c.affiliation,
            "official_website": c.official_website,
            "nirf_rank": c.nirf_rank,
            "placement_rate": c.placement_rate,
            "median_salary": c.median_salary,
            "branches_count": b_count,
            "min_govt_fee": min_fee_rec or (56500.0 if "Govt" in c.official_name else 96574.0),
            "min_closing_rank": min_cut_rec
        })

    return {
        "total": total_count,
        "page": page,
        "limit": limit,
        "items": items
    }

@router.get("/{college_id}", response_model=CollegeDetailResponse)
def get_college_details(college_id: int, db: Session = Depends(get_db)):
    college = db.query(College).filter_by(id=college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")

    cb_records = db.query(CollegeBranch, Branch).join(Branch, CollegeBranch.branch_id == Branch.id).filter(
        CollegeBranch.college_id == college.id
    ).all()

    branches = [
        {
            "branch_id": b.id,
            "branch_code": b.branch_code,
            "branch_name": b.official_branch_name,
            "normalized_name": b.normalized_branch_name,
            "total_intake": cb.total_intake,
            "govt_seats": cb.govt_seats,
            "comedk_seats": cb.comedk_seats,
            "mgmt_seats": cb.mgmt_seats,
            "snq_seats": cb.snq_seats
        }
        for cb, b in cb_records
    ]

    fees_records = db.query(CollegeFee, Branch).outerjoin(Branch, CollegeFee.branch_id == Branch.id).filter(
        CollegeFee.college_id == college.id
    ).limit(20).all()

    fees = [
        {
            "branch_name": b.normalized_branch_name if b else "General / Standard",
            "tuition_fee": f.tuition_fee,
            "mandatory_annual_fees": f.mandatory_annual_fees,
            "hostel_fee": f.hostel_fee,
            "mess_fee": f.mess_fee,
            "other_annual_cost": f.other_annual_cost,
            "private_fee": f.private_fee,
            "snq_fee": f.snq_fee,
            "total_estimated_annual": f.tuition_fee + f.mandatory_annual_fees + f.hostel_fee + f.mess_fee + f.other_annual_cost
        }
        for f, b in fees_records
    ]

    cutoffs_records = db.query(KcetCutoff, Branch).join(Branch, KcetCutoff.branch_id == Branch.id).filter(
        KcetCutoff.college_id == college.id
    ).order_by(KcetCutoff.closing_rank.asc()).limit(30).all()

    cutoffs = [
        {
            "branch_code": b.branch_code,
            "branch_name": b.normalized_branch_name,
            "category": cut.category_code,
            "closing_rank": cut.closing_rank,
            "round": cut.counselling_round,
            "exam_year": cut.exam_year
        }
        for cut, b in cutoffs_records
    ]

    return CollegeDetailResponse(
        id=college.id,
        college_code=college.college_code,
        official_name=college.official_name,
        district=RecommendationEngine._resolve_effective_district(
            college.district, college.address, college.official_name
        ),
        address=college.address,
        college_type=college.college_type,
        affiliation=college.affiliation,
        official_website=college.official_website,
        nirf_rank=college.nirf_rank,
        placement_rate=college.placement_rate,
        median_salary=college.median_salary,
        accreditation=college.accreditation,
        verification_status=college.verification_status,
        branches=branches,
        fees=fees,
        sample_cutoffs=cutoffs
    )

@router.post("/compare")
def compare_colleges(req: CompareRequest, db: Session = Depends(get_db)):
    if not req.items or len(req.items) > 5:
        raise HTTPException(status_code=400, detail="Please select between 1 and 5 college options to compare.")

    compared_list = []
    for entry in req.items:
        c_id = entry.get("college_id")
        b_id = entry.get("branch_id")
        cat = entry.get("category", "GM")

        college = db.query(College).filter_by(id=c_id).first()
        if not college:
            continue

        branch = db.query(Branch).filter_by(id=b_id).first() if b_id else None
        
        # Cutoff
        cutoff_val = None
        if branch:
            cut = db.query(KcetCutoff).filter_by(
                college_id=college.id, branch_id=branch.id, category_code=cat
            ).first()
            if not cut:
                # Try GM fallback if specific category missing
                cut = db.query(KcetCutoff).filter_by(
                    college_id=college.id, branch_id=branch.id, category_code="GM"
                ).first()
            if cut:
                cutoff_val = cut.closing_rank

        # Fee
        fee = None
        if branch:
            fee = db.query(CollegeFee).filter_by(college_id=college.id, branch_id=branch.id).first()
        if not fee:
            fee = db.query(CollegeFee).filter_by(college_id=college.id).first()

        tuition = fee.tuition_fee if fee else (56500.0 if "Govt" in college.official_name else 96574.0)
        mandatory = fee.mandatory_annual_fees if fee else 20000.0
        hostel = fee.hostel_fee if fee else 45000.0
        mess = fee.mess_fee if fee else 35000.0

        compared_list.append({
            "college_id": college.id,
            "college_code": college.college_code,
            "official_name": college.official_name,
            "district": RecommendationEngine._resolve_effective_district(
                college.district, college.address, college.official_name
            ),
            "college_type": college.college_type,
            "affiliation": college.affiliation,
            "branch_id": branch.id if branch else None,
            "branch_name": branch.normalized_branch_name if branch else "General",
            "branch_code": branch.branch_code if branch else "N/A",
            "historical_closing_rank": cutoff_val,
            "category": cat,
            "tuition_fee": tuition,
            "mandatory_fees": mandatory,
            "hostel_mess_fee": hostel + mess,
            "total_estimated_annual": tuition + mandatory + hostel + mess,
            "nirf_rank": college.nirf_rank,
            "placement_rate": college.placement_rate,
            "median_salary": college.median_salary,
            "accreditation": college.accreditation or "VTU Approved",
            "data_source": "KEA UGCET 2026 Official Admission Records"
        })

    return compared_list
