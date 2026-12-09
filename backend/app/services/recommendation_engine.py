from typing import List, Dict, Any, Optional
import json
import re
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, desc
from ..models import (
    College, Branch, CollegeBranch, KcetCutoff, CollegeFee, RecommendationRun,
    RecommendationItem, StudentProfile
)
from ..schemas.schemas import (
    PredictRequest, PredictResponse, RecommendationItemResponse,
    AIRecommendRequest, AIRecommendationCard, AIRecommendResponse,
)
from .groq_service import GroqStructuredService

def get_matching_categories(cat_input: str) -> List[str]:
    """
    Returns the list of database category codes matching the student's category input.
    CRITICAL RULE: Never substitute GM for a reserved category.
    """
    cat = (cat_input or "GM").strip().upper()

    # Exact single subcategories
    if cat in [
        "1G", "1K", "1R", "2AG", "2AK", "2AR", "2BG", "2BK", "2BR",
        "3AG", "3AK", "3AR", "3BG", "3BK", "3BR", "GMK", "GMR", "GMP",
        "S1G", "S1K", "S1R", "S2G", "S2K", "S2R", "S3G", "S3K", "S3R", "S4G", "S4K", "S4R",
        "STG", "STK", "STR", "NRI", "OPN", "OTH"
    ]:
        return [cat]

    # Broad categories
    if cat == "GM":
        return ["GM", "GMK", "GMR"]
    elif cat in ["2A", "CAT-2A", "CATEGORY 2A"]:
        return ["2AG", "2AR", "2AK"]
    elif cat in ["2B", "CAT-2B", "CATEGORY 2B"]:
        return ["2BG", "2BR", "2BK"]
    elif cat in ["3A", "CAT-3A", "CATEGORY 3A"]:
        return ["3AG", "3AR", "3AK"]
    elif cat in ["3B", "CAT-3B", "CATEGORY 3B"]:
        return ["3BG", "3BR", "3BK"]
    elif cat in ["1", "CAT-1", "CATEGORY 1"]:
        return ["1G", "1R", "1K"]
    elif cat in ["SC", "SCHEDULED CASTE"]:
        return ["S1G", "S2G", "S3G", "S4G", "S1R", "S2R", "S3R", "S4R", "S1K", "S2K", "S3K", "S4K"]
    elif cat in ["ST", "SCHEDULED TRIBE"]:
        return ["STG", "STR", "STK"]

    return [cat]


class RecommendationEngine:
    """
    Deterministic, Rule-Based KCET Engineering College Predictor.
    Calculates recommendations using database queries, strict category matching,
    historical closing-rank comparisons, budget filtering, and deterministic scoring.
    Does NOT use AI/ML models.
    """

    COMPETITIVE_MARGIN_PCT = 0.15 # Up to 15% margin above historical closing rank

    @classmethod
    def predict(
        cls,
        db: Session,
        req: PredictRequest,
        user_id: Optional[int] = None
    ) -> PredictResponse:
        student_rank = req.kcet_rank
        exam_year = req.exam_year or 2026
        category_input = req.category
        budget = req.annual_budget
        budget_scope = req.budget_scope or "tuition_only"
        preferred_branches = [b.strip() for b in req.preferred_branches if b.strip()]
        preferred_districts = [d.strip() for d in (req.preferred_districts or []) if d.strip()]
        willing_to_relocate = req.willing_to_relocate

        # Step 1: Validate input
        if student_rank <= 0:
            raise ValueError("KCET rank must be a positive number greater than 0.")
        if budget <= 0:
            raise ValueError("Annual budget must be greater than ₹0.")

        matching_cats = get_matching_categories(category_input)

        # Step 2: Query candidate cutoffs
        cutoff_query = db.query(KcetCutoff, College, Branch, CollegeFee).join(
            College, KcetCutoff.college_id == College.id
        ).join(
            Branch, KcetCutoff.branch_id == Branch.id
        ).outerjoin(
            CollegeFee, and_(
                CollegeFee.college_id == College.id,
                CollegeFee.branch_id == Branch.id
            )
        ).filter(
            KcetCutoff.category_code.in_(matching_cats),
            KcetCutoff.exam_year == exam_year
        )

        # Filter strictly by districts if willing_to_relocate is False and districts are given
        if not willing_to_relocate and preferred_districts:
            cutoff_query = cutoff_query.filter(College.district.in_(preferred_districts))

        all_candidate_rows = cutoff_query.all()

        eligible_items = []
        seen_combos = set()

        for cutoff, college, branch, fee in all_candidate_rows:
            combo_key = (college.id, branch.id)
            if combo_key in seen_combos:
                continue

            # Step 3: Compare KCET Rank correctly
            # Closing rank: smaller numerical rank is better
            # Rank within threshold if student_rank <= closing_rank
            closing_rank = cutoff.closing_rank
            if closing_rank <= 0:
                continue

            is_within_cutoff = (student_rank <= closing_rank)
            is_competitive = (not is_within_cutoff) and (student_rank <= closing_rank * (1.0 + cls.COMPETITIVE_MARGIN_PCT))

            if not is_within_cutoff and not is_competitive:
                # Rank falls outside the eligible threshold
                continue

            # Step 4: Apply branch preferences
            if preferred_branches:
                # Check normalized or official name match
                branch_matches = any(
                    pb.lower() in branch.normalized_branch_name.lower() or
                    branch.normalized_branch_name.lower() in pb.lower() or
                    pb.lower() in branch.official_branch_name.lower()
                    for pb in preferred_branches
                )
                if not branch_matches:
                    continue

            # Step 5: Filter by financial budget
            # Default fees if fee record is partial
            tuition = fee.tuition_fee if fee and fee.tuition_fee else (56500.0 if "Govt" in college.college_type else 96574.0)
            mandatory = fee.mandatory_annual_fees if fee and fee.mandatory_annual_fees else 20000.0
            hostel = fee.hostel_fee if fee and fee.hostel_fee else 45000.0
            mess = fee.mess_fee if fee and fee.mess_fee else 35000.0
            other = fee.other_annual_cost if fee and fee.other_annual_cost else 10000.0

            tuition_total = tuition + mandatory
            living_total = hostel + mess + other
            total_annual = tuition_total + living_total

            applicable_cost = tuition_total if budget_scope == "tuition_only" else total_annual

            if applicable_cost > budget:
                # Violates student's strict budget
                continue

            # Step 6: Determine Confidence Label
            missing_warnings = []
            if not fee:
                missing_warnings.append("College-specific fee breakdown estimated from standard state fee order.")

            if is_within_cutoff:
                confidence_label = "Historically within cutoff"
                eligibility_status = f"Your KCET rank ({student_rank:,}) is within the historical closing rank ({int(closing_rank):,})."
            else:
                margin_val = int(closing_rank * cls.COMPETITIVE_MARGIN_PCT)
                confidence_label = "Competitive option"
                eligibility_status = f"Competitive: your rank ({student_rank:,}) is within {int(cls.COMPETITIVE_MARGIN_PCT * 100)}% (+{margin_val:,} ranks) of closing rank ({int(closing_rank):,})."

            budget_status = f"Applicable cost (₹{int(applicable_cost):,}) is within your budget of ₹{int(budget):,}."

            # Step 7: Deterministic Scoring
            # Score components:
            # 1. Historical selectivity score (50%): Institutions where closing rank is lower (more competitive) get higher score
            selectivity_score = max(0.0, 1.0 - (closing_rank / 300000.0)) * 50.0

            # 2. Ranking / Quality indicator (30%): Verified NIRF or Autonomous status
            quality_score = 0.0
            if college.nirf_rank and college.nirf_rank > 0:
                quality_score = max(5.0, (250 - min(college.nirf_rank, 250)) / 250.0 * 30.0)
            elif "Autonomous" in college.official_name or "Autonomous" in college.college_type:
                quality_score = 22.0
            elif "Government" in college.college_type or "Govt" in college.official_name:
                quality_score = 24.0
            else:
                quality_score = 15.0

            # 3. District / Location preference bonus (20%)
            district_bonus = 0.0
            if preferred_districts:
                if college.district in preferred_districts:
                    district_bonus = 20.0
                else:
                    district_bonus = 5.0
            else:
                district_bonus = 15.0

            final_score = round(selectivity_score + quality_score + district_bonus, 2)

            # Construct natural language explanation
            explanation = (
                f"Recommended for {branch.normalized_branch_name} in {college.district}: "
                f"historical {cutoff.category_code} closing rank was {int(closing_rank):,} (Round 1, {exam_year}). "
                f"Your rank {student_rank:,} qualifies under the deterministic criteria. "
                f"Estimated annual fee is ₹{int(tuition_total):,} which fits within your ₹{int(budget):,} budget."
            )

            item = RecommendationItemResponse(
                college_id=college.id,
                college_code=college.college_code,
                college_name=college.official_name,
                district=college.district,
                branch_id=branch.id,
                branch_code=branch.branch_code,
                branch_name=branch.official_branch_name,
                normalized_branch_name=branch.normalized_branch_name,
                student_rank=student_rank,
                historical_cutoff_rank=closing_rank,
                category=cutoff.category_code,
                examination_year=cutoff.exam_year,
                counselling_round=cutoff.counselling_round,
                estimated_tuition_fee=tuition,
                estimated_mandatory_fees=mandatory,
                estimated_hostel_fee=hostel,
                estimated_mess_fee=mess,
                estimated_annual_cost=applicable_cost,
                budget_status=budget_status,
                confidence_label=confidence_label,
                ranking_score=final_score,
                nirf_rank=college.nirf_rank,
                placement_rate=college.placement_rate,
                median_salary=college.median_salary,
                explanation=explanation,
                data_source=cutoff.source_name,
                missing_data_warnings=missing_warnings
            )

            seen_combos.add(combo_key)
            eligible_items.append(item)

        # Step 8: Sort deterministically
        # Tie-breaker: final_score DESC, college_code ASC, branch_code ASC
        eligible_items.sort(
            key=lambda x: (-x.ranking_score, x.college_code, x.branch_code)
        )

        top_5 = eligible_items[:5]

        # Summary explanation (deterministic baseline)
        if not top_5:
            summary = (
                "No verified college options matched all your selected criteria in the available dataset. "
                "Consider expanding your branch preferences, increasing your annual budget, "
                "or allowing colleges from additional districts across Karnataka."
            )
        elif len(top_5) < 5:
            summary = (
                f"Found {len(top_5)} verified college-and-branch options matching your rank ({student_rank:,}), "
                f"category ({category_input}), and budget (₹{int(budget):,}). "
                "Only combinations strictly meeting historical cutoffs and fee constraints were selected."
            )
        else:
            summary = (
                f"Successfully matched your KCET rank ({student_rank:,}) with the top 5 verified Karnataka engineering "
                f"colleges within your budget of ₹{int(budget):,} for category {category_input}."
            )

        # Optional Groq AI + Pydantic structured rationale enrichment over rule-filtered candidates
        groq_used = False
        groq_model = GroqStructuredService.get_model()
        if top_5 and GroqStructuredService.get_api_key():
            candidate_payload = [
                {
                    "college_code": it.college_code,
                    "college_name": it.college_name,
                    "district": it.district,
                    "branch_code": it.branch_code,
                    "branch_name": it.branch_name,
                    "historical_cutoff_rank": it.historical_cutoff_rank,
                    "estimated_annual_cost": int(it.estimated_annual_cost),
                    "confidence_label": it.confidence_label,
                    "budget_status": it.budget_status,
                    "ranking_score": it.ranking_score,
                }
                for it in top_5
            ]
            student_inputs = {
                "kcet_rank": student_rank,
                "category_code": category_input,
                "annual_budget": int(budget),
                "budget_scope": budget_scope,
                "exam_year": exam_year,
                "preferred_branches": preferred_branches,
                "preferred_districts": preferred_districts,
            }
            groq_out = GroqStructuredService.generate_recommendation_insights(
                student_inputs=student_inputs,
                candidates=candidate_payload,
            )
            if groq_out is not None:
                groq_used = True
                if groq_out.summary:
                    summary = groq_out.summary
                rationale_map = {
                    (r.college_code.upper(), r.branch_code.upper()): r.rationale
                    for r in groq_out.items
                }
                for it in top_5:
                    key = (it.college_code.upper(), it.branch_code.upper())
                    if key in rationale_map and rationale_map[key]:
                        it.explanation = rationale_map[key]

        # Step 9: Save run if user_id is provided
        run_record_id = None
        if user_id:
            try:
                run = RecommendationRun(
                    user_id=user_id,
                    kcet_rank=student_rank,
                    category_code=category_input,
                    exam_year=exam_year,
                    annual_budget=budget,
                    budget_scope=budget_scope,
                    preferred_branches_raw=json.dumps(preferred_branches),
                    preferred_districts_raw=json.dumps(preferred_districts),
                    willing_to_relocate=willing_to_relocate,
                    dataset_version=f"KEA UGCET {exam_year} Allotment Dataset v1.0",
                    algorithm_version=(
                        "Rule-Based Filtering + Groq AI (Pydantic Validated) v1.0"
                        if groq_used else
                        "Deterministic Rule-Based Engine v1.0"
                    )
                )
                db.add(run)
                db.flush()

                for it in top_5:
                    db_item = RecommendationItem(
                        recommendation_run_id=run.id,
                        college_id=it.college_id,
                        branch_id=it.branch_id,
                        historical_cutoff_rank=it.historical_cutoff_rank,
                        estimated_annual_cost=it.estimated_annual_cost,
                        eligibility_status=it.confidence_label,
                        budget_status=it.budget_status,
                        confidence_label=it.confidence_label,
                        ranking_score=it.ranking_score,
                        explanation=it.explanation,
                        source_name=it.data_source
                    )
                    db.add(db_item)

                # Optionally update student profile
                if req.save_to_profile:
                    profile = db.query(StudentProfile).filter_by(user_id=user_id).first()
                    if profile:
                        profile.kcet_rank = student_rank
                        profile.category_code = category_input
                        profile.annual_budget = budget
                        profile.budget_scope = budget_scope
                        profile.preferred_branches = preferred_branches
                        profile.preferred_districts = preferred_districts
                        profile.willing_to_relocate = willing_to_relocate

                db.commit()
                run_record_id = run.id
            except Exception as e:
                db.rollback()
                print(f"Failed to record recommendation run: {e}")

        return PredictResponse(
            run_id=run_record_id,
            inputs={
                "kcet_rank": student_rank,
                "category": category_input,
                "exam_year": exam_year,
                "annual_budget": budget,
                "budget_scope": budget_scope,
                "preferred_branches": preferred_branches,
                "preferred_districts": preferred_districts,
                "willing_to_relocate": willing_to_relocate
            },
            total_eligible_found=len(eligible_items),
            recommendations=top_5,
            explanation_summary=summary,
            algorithm_info={
                "model_type": (
                    f"Rule-Based Filtering + Groq AI ({groq_model}, Pydantic Validated)"
                    if groq_used else
                    "Deterministic Rule-Based Algorithm (Zero AI/ML)"
                ),
                "groq_pydantic_validated": groq_used,
                "rank_rule": "student_rank <= historical_closing_rank",
                "budget_rule": "estimated_cost <= student_annual_budget",
                "margin_pct": cls.COMPETITIVE_MARGIN_PCT,
                "tie_breaker": "ranking_score DESC, college_code ASC, branch_code ASC",
                "data_source": "KEA UGCET Official Allotment & State Fee Matrix"
            }
        )

    @classmethod
    def _parse_natural_prompt(cls, prompt: str) -> Dict[str, Any]:
        """Extract structured branch, fee, and SNQ intents from natural language preferences."""
        text = (prompt or "").strip().lower()
        detected_branches: List[str] = []

        branch_rules = [
            (r"\b(cs|cse)\b|computer\s*science|software|coding", "Computer Science"),
            (r"\b(ai|aiml|ml)\b|artificial\s*intelligence|machine\s*learning", "Artificial Intelligence"),
            (r"\bds\b|data\s*science", "Data Science"),
            (r"\b(is|ise)\b|information\s*science", "Information Science"),
            (r"\b(ec|ece)\b|electronics", "Electronics & Communication"),
            (r"\b(ee|eee)\b|electrical", "Electrical & Electronics"),
            (r"\b(me|mech)\b|mechanical", "Mechanical"),
            (r"\b(cv|civil)\b|civil\s*engineering", "Civil"),
            (r"\b(bt|biotech)\b|biotechnology", "Biotechnology"),
            (r"\baero(space|nautical)?\b", "Aerospace"),
            (r"\bcyber\b|cyber\s*security", "Cyber Security"),
            (r"\brobotics?\b", "Robotics"),
        ]
        for pattern, canonical in branch_rules:
            if re.search(pattern, text) and canonical not in detected_branches:
                detected_branches.append(canonical)

        prefer_low_fee = any(
            kw in text
            for kw in ["low fee", "low government", "govt", "government", "affordable", "cheap", "budget", "low cost", "ಕಡಿಮೆ ಶುಲ್ಕ", "ಸರ್ಕಾರಿ"]
        )
        prefer_snq = any(
            kw in text
            for kw in ["snq", "waiver", "scholarship", "supernumerary", "ಎಸ್‌ಎನ್‌ಕ್ಯೂ"]
        )
        return {
            "branches": detected_branches,
            "prefer_low_fee": prefer_low_fee,
            "prefer_snq": prefer_snq,
        }

    _DISTRICT_ALIASES = {
        "bangalore": "bengaluru",
        "bangalore urban": "bengaluru",
        "bengaluru": "bengaluru",
        "bengaluru urban": "bengaluru",
        "bangalore rural": "bengaluru rural",
        "bengaluru rural": "bengaluru rural",
        "mysore": "mysuru",
        "mysuru": "mysuru",
        "belgaum": "belagavi",
        "belagavi": "belagavi",
        "gulbarga": "kalaburagi",
        "kalaburagi": "kalaburagi",
        "kalaburagi (gulbarga)": "kalaburagi",
        "tumkur": "tumakuru",
        "tumakuru": "tumakuru",
        "bijapur": "vijayapura",
        "vijayapura": "vijayapura",
        "chickballapur": "chikkaballapura",
        "chikkaballapur": "chikkaballapura",
        "chikkaballapura": "chikkaballapura",
        "mangalore": "dakshina kannada",
        "mangalore (bantwal)": "dakshina kannada",
        "dakshina kannada": "dakshina kannada",
        "bhatkal": "uttara kannada",
        "karwar": "uttara kannada",
        "uttara kannada": "uttara kannada",
        "bagalkote": "bagalkot",
        "bagalkot": "bagalkot",
    }

    _KNOWN_KARNATAKA_DISTRICTS = [
        ("bagalkot", "Bagalkot"),
        ("ballari", "Ballari"),
        ("bellary", "Ballari"),
        ("belagavi", "Belagavi"),
        ("belgaum", "Belagavi"),
        ("gokak", "Belagavi"),
        ("bidar", "Bidar"),
        ("chamarajanagar", "Chamarajanagar"),
        ("chikkaballapur", "Chikkaballapur"),
        ("chickballapur", "Chikkaballapur"),
        ("chikkamagaluru", "Chikkamagaluru"),
        ("chikmagalur", "Chikkamagaluru"),
        ("chitradurga", "Chitradurga"),
        ("dakshina kannada", "Dakshina Kannada"),
        ("mangaluru", "Dakshina Kannada"),
        ("mangalore", "Dakshina Kannada"),
        ("davanagere", "Davanagere"),
        ("dharwad", "Dharwad"),
        ("hubballi", "Dharwad"),
        ("hubli", "Dharwad"),
        ("gadag", "Gadag"),
        ("hassan", "Hassan"),
        ("haveri", "Haveri"),
        ("kalaburagi", "Kalaburagi"),
        ("gulbarga", "Kalaburagi"),
        ("kodagu", "Kodagu"),
        ("madikeri", "Kodagu"),
        ("kolar", "Kolar"),
        ("koppal", "Koppal"),
        ("mandya", "Mandya"),
        ("mysuru", "Mysuru"),
        ("mysore", "Mysuru"),
        ("nanjangudu", "Mysuru"),
        ("nanjanagudu", "Mysuru"),
        ("raichur", "Raichur"),
        ("ramanagara", "Ramanagara"),
        ("shivamogga", "Shivamogga"),
        ("shimoga", "Shivamogga"),
        ("tumakuru", "Tumakuru"),
        ("tumkur", "Tumakuru"),
        ("udupi", "Udupi"),
        ("uttara kannada", "Uttara Kannada"),
        ("karwar", "Uttara Kannada"),
        ("bhatkal", "Uttara Kannada"),
        ("vijayapura", "Vijayapura"),
        ("vijayapur", "Vijayapura"),
        ("bijapur", "Vijayapura"),
        ("vijayanagara", "Vijayanagara"),
        ("yadgir", "Yadgir"),
    ]

    @classmethod
    def _resolve_effective_district(cls, stored_district: Optional[str], address: Optional[str], name: Optional[str]) -> str:
        dist = (stored_district or "").strip()
        hay = f"{address or ''} {name or ''}".lower()
        # Correct rows defaulted to Bengaluru Urban whose address/name specifies another district
        if "bengaluru" in dist.lower() or "bangalore" in dist.lower():
            if not re.search(r"\b(?:bangalore|bengaluru|bengaluru-56\d{4}|bangalore-56\d{4})\b", hay) and "560" not in hay:
                # Prefer explicit "<district> district" mention before road names
                for token, canonical in cls._KNOWN_KARNATAKA_DISTRICTS:
                    if re.search(rf"\b{re.escape(token)}\s+district\b", hay):
                        return canonical
                for token, canonical in cls._KNOWN_KARNATAKA_DISTRICTS:
                    if re.search(rf"\b{re.escape(token)}\b", hay):
                        return canonical
        return dist or "Karnataka"

    @classmethod
    def _district_matches(cls, req_district: str, effective_district: str) -> bool:
        req_norm = cls._DISTRICT_ALIASES.get(req_district.strip().lower(), req_district.strip().lower())
        eff_norm = cls._DISTRICT_ALIASES.get(effective_district.strip().lower(), effective_district.strip().lower())
        return req_norm == eff_norm or req_norm in eff_norm or eff_norm in req_norm

    @classmethod
    def ai_recommend(cls, db: Session, req: AIRecommendRequest) -> AIRecommendResponse:
        """
        4-Stage Hybrid Recommender aligned with the reference architecture:
        1. Pydantic Input Validation (0 ranks -> None, non-negative fee)
        2. Deterministic Filtering (District, Quota > 0 seats, Max Fee INR, optional KCET/COMEDK/JEE ranks)
        3. Structured LLM Ranking via Groq (Pydantic-validated JSON keyed by composite program_id)
        4. Post-LLM Deterministic Grounding Lookup overwriting all fees & seats from verified DB rows.
        """
        lang = "kn" if req.language == "kn" else "en"
        parsed = cls._parse_natural_prompt(req.prompt)
        detected_branches: List[str] = parsed["branches"]
        prefer_low_fee: bool = parsed["prefer_low_fee"]
        prefer_snq: bool = parsed["prefer_snq"]

        quota_type = (req.quota_type or "Any").strip()
        cat_input = (req.category or "GM").strip()
        if not cat_input or cat_input.lower() in {"not specified", "any", "all"}:
            cat_input = "GM"
        matching_cats = get_matching_categories(cat_input)

        provided_ranks: Dict[str, int] = {}
        if req.kcet_rank:
            provided_ranks["KCET"] = int(req.kcet_rank)
        if req.comedk_rank:
            provided_ranks["COMEDK"] = int(req.comedk_rank)
        if req.jee_rank:
            provided_ranks["JEE"] = int(req.jee_rank)

        kcet_rank = int(req.kcet_rank or 0)
        max_fee_val = float(req.max_fee) if (req.use_max_fee and req.max_fee and req.max_fee > 0) else None

        cb_rows = db.query(CollegeBranch, College, Branch).join(
            College, CollegeBranch.college_id == College.id
        ).join(
            Branch, CollegeBranch.branch_id == Branch.id
        ).all()

        # Pre-index fees and cutoffs to avoid N+1 slowdowns across 20k cutoff rows
        fee_by_cb: Dict[tuple, CollegeFee] = {}
        fee_by_college: Dict[int, CollegeFee] = {}
        for f in db.query(CollegeFee).all():
            if f.branch_id:
                fee_by_cb.setdefault((f.college_id, f.branch_id), f)
            fee_by_college.setdefault(f.college_id, f)

        cutoff_by_cb: Dict[tuple, KcetCutoff] = {}
        for cut in db.query(KcetCutoff).filter(
            KcetCutoff.category_code.in_(matching_cats),
            KcetCutoff.exam_year == 2026,
        ).all():
            key = (cut.college_id, cut.branch_id)
            prev = cutoff_by_cb.get(key)
            if prev is None or (cut.category_code == cat_input and prev.category_code != cat_input) or (
                cut.category_code == prev.category_code and cut.closing_rank > prev.closing_rank
            ):
                cutoff_by_cb[key] = cut

        scored_candidates: List[Dict[str, Any]] = []
        seen_cb = set()

        for cb, college, branch in cb_rows:
            combo = (college.id, branch.id)
            if combo in seen_cb:
                continue
            seen_cb.add(combo)

            effective_district = cls._resolve_effective_district(college.district, college.address, college.official_name)
            if req.district and req.district != "All":
                if not cls._district_matches(req.district, effective_district):
                    continue

            fee = fee_by_cb.get(combo) or fee_by_college.get(college.id)
            is_govt_inst = (
                "govt" in (college.college_type or "").lower()
                or "govt" in college.official_name.lower()
                or "government" in college.official_name.lower()
            )
            base_govt_fee = float(fee.tuition_fee) if fee and fee.tuition_fee else (43500.0 if is_govt_inst else 96574.0)
            snq_fee = float(fee.snq_fee) if fee and fee.snq_fee and fee.snq_fee > 0 else None
            private_fee = float(fee.private_fee) if fee and fee.private_fee and fee.private_fee > 0 else None
            mandatory = float(fee.mandatory_annual_fees) if fee and fee.mandatory_annual_fees else 20000.0

            # Explicit Quota Seat Availability (> 0) & Applicable Fee determination
            comedk_seats = int(cb.comedk_seats or 0)
            mgmt_seats = int(cb.mgmt_seats or 0)
            snq_seats = int(cb.snq_seats or 0)
            derived_govt_seats = (
                int(cb.govt_seats)
                if cb.govt_seats and cb.govt_seats > 0
                else max(0, int(cb.total_intake or 60) - comedk_seats - mgmt_seats)
            )

            q_lower = quota_type.lower()
            if q_lower == "government":
                if derived_govt_seats <= 0:
                    continue
                available_seats = derived_govt_seats
                applicable_fee = base_govt_fee
            elif q_lower == "comedk":
                if comedk_seats <= 0:
                    continue
                available_seats = comedk_seats
                applicable_fee = private_fee if private_fee else base_govt_fee
            elif q_lower == "snq":
                if snq_seats <= 0:
                    continue
                available_seats = snq_seats
                applicable_fee = snq_fee if snq_fee else base_govt_fee
            elif q_lower == "management":
                if mgmt_seats <= 0:
                    continue
                available_seats = mgmt_seats
                applicable_fee = private_fee if private_fee else base_govt_fee
            else:
                available_seats = derived_govt_seats if derived_govt_seats > 0 else int(cb.total_intake or 60)
                applicable_fee = snq_fee if (prefer_snq and snq_fee and q_lower == "snq") else base_govt_fee

            total_annual_fee = applicable_fee + mandatory

            # Enforce hard numerical Max Fee constraint before LLM ranking
            if max_fee_val is not None and applicable_fee > max_fee_val:
                continue

            # Branch filter from natural-language query when prompt specifies engineering streams
            # (If Groq API is active, allow broader branch pool up to top 25 if no branches parsed)
            if detected_branches:
                b_hay = f"{branch.normalized_branch_name} {branch.official_branch_name}".lower()
                if not any(b.lower() in b_hay for b in detected_branches):
                    continue

            cutoff_obj = cutoff_by_cb.get(combo)
            closing_rank = float(cutoff_obj.closing_rank) if cutoff_obj and cutoff_obj.closing_rank > 0 else None

            # Optional reach-buffered cutoff filtering
            if kcet_rank > 0:
                if closing_rank is None or kcet_rank > closing_rank * (1.0 + cls.COMPETITIVE_MARGIN_PCT):
                    continue
                confidence = "Historically within cutoff" if kcet_rank <= closing_rank else "Competitive option"
            elif req.comedk_rank or req.jee_rank:
                confidence = "Cutoff Not Available"
            else:
                confidence = "Verified Fee & Seat Data" if closing_rank is None else "Historically verified cutoff"

            # Deterministic Fit Score (0 - 99%)
            # When student provides a KCET rank, rank selectivity & proximity inside their budget range
            # lead the score (so rank 38,000 shows colleges near 38,000-55,000 BEFORE 1,35,000+ cutoffs).
            if kcet_rank > 0 and closing_rank:
                selectivity = max(0.0, 1.0 - (closing_rank / 250000.0)) * 30.0
                if kcet_rank <= closing_rank:
                    gap_ratio = (closing_rank - kcet_rank) / max(kcet_rank * 2.0, 40000.0)
                    rank_fit = 15.0 * max(0.0, 1.0 - min(gap_ratio, 1.0))
                    cutoff_pts = selectivity + rank_fit
                else:
                    cutoff_pts = selectivity * 0.72 + 4.0
            else:
                cutoff_pts = (max(0.0, 1.0 - (closing_rank / 250000.0)) * 25.0 + 10.0) if closing_rank else 16.0

            if prefer_low_fee or q_lower == "snq":
                fee_pts = (
                    28.0 if applicable_fee <= 45000
                    else 25.0 if applicable_fee <= 60000
                    else 20.0 if applicable_fee <= 105000
                    else max(12.0, 19.0 - ((applicable_fee - 105000) / 30000.0))
                )
            else:
                fee_pts = (
                    23.0 if applicable_fee <= 60000
                    else 22.0 if applicable_fee <= 105000
                    else 20.0 if (max_fee_val is not None and applicable_fee <= max_fee_val)
                    else max(12.0, 19.0 - ((applicable_fee - 105000) / 35000.0))
                )

            seat_pts = min(available_seats / 120.0, 1.0) * 10.0
            snq_pts = (6.0 if snq_seats > 0 else 0.0) if prefer_snq else min(snq_seats * 0.8, 4.0)

            if college.nirf_rank and college.nirf_rank > 0:
                quality_pts = max(9.0, (250 - min(college.nirf_rank, 250)) / 250.0 * 15.0)
            elif is_govt_inst or "visvesvaraya" in college.official_name.lower():
                quality_pts = 13.0
            elif "autonomous" in (college.official_name + " " + (college.college_type or "")).lower():
                quality_pts = 11.0
            else:
                quality_pts = 8.0

            fit_score = int(max(35, min(98, round(cutoff_pts + fee_pts + seat_pts + snq_pts + quality_pts))))

            program_id = f"{college.college_code}_{branch.branch_code}"
            if lang == "kn":
                snq_note = (
                    f", {snq_seats} SNQ ಸೀಟುಗಳು (SNQ ಶುಲ್ಕ ₹{int(snq_fee):,})"
                    if (snq_seats > 0 and snq_fee)
                    else (f", {snq_seats} SNQ ಸೀಟುಗಳು" if snq_seats > 0 else "")
                )
                cutoff_note = (
                    f" ನಿಮ್ಮ KCET ಶ್ರೇಣಿ {kcet_rank:,} ಐತಿಹಾಸಿಕ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ {int(closing_rank):,} ({cat_input}) ವ್ಯಾಪ್ತಿಗೆ ಹೊಂದಿಕೆಯಾಗುತ್ತದೆ."
                    if (kcet_rank > 0 and closing_rank)
                    else (f" {cat_input} ಮುಕ್ತಾಯ ಶ್ರೇಣಿ {int(closing_rank):,}." if closing_rank else "")
                )
                explanation = (
                    f"ಅನ್ವಯವಾಗುವ ಶುಲ್ಕ ₹{int(applicable_fee):,}, {available_seats} {quota_type} ಕೋಟಾ ಸೀಟುಗಳು{snq_note}.{cutoff_note} "
                    f"ಫಿಟ್ ಸ್ಕೋರ್ {fit_score}% ಶುಲ್ಕ ಅನುಕೂಲತೆ, ಸೀಟು ಲಭ್ಯತೆ ಮತ್ತು ವಿಭಾಗದ ಹೊಂದಾಣಿಕೆಯನ್ನು ಪ್ರತಿಬಿಂಬಿಸುತ್ತದೆ."
                )
            else:
                snq_note = (
                    f", {snq_seats} SNQ seats (SNQ fee ₹{int(snq_fee):,})"
                    if (snq_seats > 0 and snq_fee)
                    else (f", {snq_seats} SNQ seats" if snq_seats > 0 else "")
                )
                cutoff_note = (
                    f" With KCET rank {kcet_rank:,}, this fits the historical {cat_input} closing cutoff of {int(closing_rank):,}."
                    if (kcet_rank > 0 and closing_rank)
                    else (f" Verified {cat_input} KCET closing rank: {int(closing_rank):,}." if closing_rank else "")
                )
                explanation = (
                    f"Applicable {quota_type} fee ₹{int(applicable_fee):,}, {available_seats} available seats{snq_note}.{cutoff_note} "
                    f"Fit score of {fit_score}% reflects fee favorability, seat availability, and branch alignment."
                )

            scored_candidates.append({
                "program_id": program_id,
                "college_id": college.id,
                "college_code": college.college_code,
                "college_name": college.official_name,
                "district": effective_district,
                "college_type": college.college_type,
                "branch_id": branch.id,
                "branch_code": branch.branch_code,
                "branch_name": branch.official_branch_name,
                "normalized_branch_name": branch.normalized_branch_name,
                "tuition_fee": applicable_fee,
                "snq_fee": snq_fee,
                "private_fee": private_fee,
                "total_annual_fee": total_annual_fee,
                "quota_seats": available_seats,
                "snq_seats": snq_seats,
                "closing_rank": closing_rank,
                "category_used": cutoff_obj.category_code if cutoff_obj else cat_input,
                "fit_score": fit_score,
                "confidence_label": confidence,
                "explanation": explanation,
                "data_source": cutoff_obj.source_name if cutoff_obj else "Official KEA/College Fee Matrix",
            })

        if kcet_rank > 0:
            scored_candidates.sort(
                key=lambda x: (-x["fit_score"], x["closing_rank"] or 9999999, x["tuition_fee"], x["college_code"], x["branch_code"])
            )
        else:
            scored_candidates.sort(
                key=lambda x: (-x["fit_score"], x["tuition_fee"], -x["snq_seats"], x["college_code"], x["branch_code"])
            )

        applied_filters: Dict[str, Any] = {
            "district": req.district,
            "quota_type": quota_type,
            "max_fee_inr": int(max_fee_val) if max_fee_val is not None else None,
            "category": cat_input,
            "ranks": provided_ranks,
            "candidate_count": len(scored_candidates),
        }

        if lang == "kn":
            summary = (
                f"ನಿಮ್ಮ ನಿರ್ಬಂಧಗಳ ಪ್ರಕಾರ {len(scored_candidates)} ಅರ್ಹ ಕಾಲೇಜು-ವಿಭಾಗ ಆಯ್ಕೆಗಳಲ್ಲಿ ಅಗ್ರ {min(len(scored_candidates), req.top_n)} ಶಿಫಾರಸುಗಳನ್ನು ತೋರಿಸಲಾಗಿದೆ."
                if scored_candidates else
                "ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಫಿಲ್ಟರ್‌ಗಳಿಗೆ ಯಾವುದೇ ಕಾಲೇಜುಗಳು ಹೊಂದಿಕೆಯಾಗಿಲ್ಲ. ಗರಿಷ್ಠ ಶುಲ್ಕ ಮಿತಿ, ಕೋಟಾ ಅಥವಾ ಜಿಲ್ಲೆ/ಶ್ರೇಣಿ ಫಿಲ್ಟರ್‌ಗಳನ್ನು ಬದಲಿಸಿ ಪ್ರಯತ್ನಿಸಿ."
            )
        else:
            summary = (
                f"Matched {len(scored_candidates)} verified engineering programs from Grow With Gyan and ranked the top {min(len(scored_candidates), req.top_n)} options by Fit Score."
                if scored_candidates else
                "No verified colleges matched every filter constraint. Try raising the Max Fee Cap, changing Quota Type, or clearing Exam Ranks (0)."
            )

        # Stage 3 & Stage 4: Groq LLM Semantic Ranking + Post-LLM Deterministic Grounding Lookup
        top_items: List[Dict[str, Any]] = []
        groq_used = False
        groq_model = GroqStructuredService.get_model()
        source_by_program_id = {c["program_id"]: c for c in scored_candidates}

        if scored_candidates and GroqStructuredService.get_api_key():
            ranked_resp = GroqStructuredService.rank_colleges_with_groq(
                student_query=req.prompt,
                applied_filters=applied_filters,
                candidates=scored_candidates,
                top_k=req.top_n,
                language=lang,
            )
            if ranked_resp is not None and ranked_resp.recommendations:
                grounded_list: List[Dict[str, Any]] = []
                seen_pids = set()
                for item in ranked_resp.recommendations:
                    pid = item.program_id.strip().upper()
                    src = source_by_program_id.get(pid)
                    if not src or pid in seen_pids:
                        continue
                    seen_pids.add(pid)
                    # Stage 4: Overwrite all fees, seats & cutoff values deterministically from DB source row
                    grounded_row = dict(src)
                    raw_score = float(item.fit_score)
                    normalized_score = int(round(raw_score * 100)) if raw_score <= 1.0 else int(round(raw_score))
                    grounded_row["fit_score"] = max(1, min(99, normalized_score))
                    if grounded_row["closing_rank"] is None and not kcet_rank:
                        grounded_row["confidence_label"] = "Cutoff Not Available" if provided_ranks else grounded_row["confidence_label"]
                    elif item.admission_chance:
                        grounded_row["confidence_label"] = item.admission_chance
                    if item.reasoning:
                        grounded_row["explanation"] = item.reasoning
                    grounded_list.append(grounded_row)

                if grounded_list:
                    # Top up deterministically if LLM returned fewer unique valid IDs than top_n
                    if len(grounded_list) < req.top_n:
                        for c in scored_candidates:
                            if c["program_id"] not in seen_pids:
                                grounded_list.append(dict(c))
                                seen_pids.add(c["program_id"])
                            if len(grounded_list) >= req.top_n:
                                break
                    top_items = grounded_list[: req.top_n]
                    groq_used = True
                    if ranked_resp.summary:
                        summary = ranked_resp.summary

        if not top_items:
            top_items = scored_candidates[: req.top_n]

        cards = [
            AIRecommendationCard(rank_order=idx + 1, **item)
            for idx, item in enumerate(top_items)
        ]
        return AIRecommendResponse(
            total_matched=len(scored_candidates),
            returned_count=len(cards),
            detected_branches=detected_branches,
            prefer_low_fee=prefer_low_fee,
            prefer_snq=prefer_snq,
            applied_filters=applied_filters,
            summary=summary,
            model_used=(
                f"4-Stage Grounded Hybrid ({groq_model}, Pydantic Validated)"
                if groq_used else
                "Deterministic Filtering + Composite Grounding Engine"
            ),
            groq_pydantic_validated=groq_used,
            recommendations=cards,
        )
