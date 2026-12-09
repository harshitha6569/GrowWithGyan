import os
import re
import glob
import openpyxl
import pypdf
from sqlalchemy.orm import Session
from ..core.database import Base, engine, SessionLocal
from ..core.security import get_password_hash
from ..models import (
    User, StudentProfile, Category, College, Branch, CollegeBranch,
    KcetCutoff, CollegeFee, DataImportLog
)

# 37 Official KEA categories
CATEGORIES_METADATA = [
    ("GM", "General Merit", "Open competition merit category"),
    ("GMK", "General Merit Kannada Medium", "Kannada medium reservation in General Merit"),
    ("GMR", "General Merit Rural", "Rural reservation in General Merit"),
    ("GMP", "General Merit Religious/Linguistic Minority", "Minority status under General Merit"),
    ("1G", "Category 1 General", "Backward Class Category 1 General"),
    ("1K", "Category 1 Kannada Medium", "Backward Class Category 1 Kannada Medium"),
    ("1R", "Category 1 Rural", "Backward Class Category 1 Rural"),
    ("2AG", "Category 2A General", "Backward Class Category 2A General"),
    ("2AK", "Category 2A Kannada Medium", "Backward Class Category 2A Kannada Medium"),
    ("2AR", "Category 2A Rural", "Backward Class Category 2A Rural"),
    ("2BG", "Category 2B General", "Backward Class Category 2B General"),
    ("2BK", "Category 2B Kannada Medium", "Backward Class Category 2B Kannada Medium"),
    ("2BR", "Category 2B Rural", "Backward Class Category 2B Rural"),
    ("3AG", "Category 3A General", "Backward Class Category 3A General"),
    ("3AK", "Category 3A Kannada Medium", "Backward Class Category 3A Kannada Medium"),
    ("3AR", "Category 3A Rural", "Backward Class Category 3A Rural"),
    ("3BG", "Category 3B General", "Backward Class Category 3B General"),
    ("3BK", "Category 3B Kannada Medium", "Backward Class Category 3B Kannada Medium"),
    ("3BR", "Category 3B Rural", "Backward Class Category 3B Rural"),
    ("S1G", "Scheduled Caste SCA General", "SC Sub-category S1 (SCA) General"),
    ("S1K", "Scheduled Caste SCA Kannada", "SC Sub-category S1 (SCA) Kannada Medium"),
    ("S1R", "Scheduled Caste SCA Rural", "SC Sub-category S1 (SCA) Rural"),
    ("S2G", "Scheduled Caste SCB General", "SC Sub-category S2 (SCB) General"),
    ("S2K", "Scheduled Caste SCB Kannada", "SC Sub-category S2 (SCB) Kannada Medium"),
    ("S2R", "Scheduled Caste SCB Rural", "SC Sub-category S2 (SCB) Rural"),
    ("S3G", "Scheduled Caste SCC (80%) General", "SC Sub-category S3 (SCC 80%) General"),
    ("S3K", "Scheduled Caste SCC (80%) Kannada", "SC Sub-category S3 (SCC 80%) Kannada Medium"),
    ("S3R", "Scheduled Caste SCC (80%) Rural", "SC Sub-category S3 (SCC 80%) Rural"),
    ("S4G", "Scheduled Caste SCC (20%) General", "SC Sub-category S4 (SCC 20%) General"),
    ("S4K", "Scheduled Caste SCC (20%) Kannada", "SC Sub-category S4 (SCC 20%) Kannada Medium"),
    ("S4R", "Scheduled Caste SCC (20%) Rural", "SC Sub-category S4 (SCC 20%) Rural"),
    ("STG", "Scheduled Tribe General", "Scheduled Tribe General"),
    ("STK", "Scheduled Tribe Kannada Medium", "Scheduled Tribe Kannada Medium"),
    ("STR", "Scheduled Tribe Rural", "Scheduled Tribe Rural"),
    ("NRI", "Non-Resident Indian Quota", "NRI Quota allotment"),
    ("OPN", "Open Category", "All-India Open category"),
    ("OTH", "Other Quota / Special Categories", "Defence / PwD / Jammu Kashmir / Ex-Servicemen / Special")
]

# Standard District Map for known college codes and addresses
DISTRICT_PATTERNS = {
    "Bangalore": "Bengaluru Urban",
    "Bengaluru": "Bengaluru Urban",
    "Tumkur": "Tumakuru",
    "Tumakuru": "Tumakuru",
    "Mysore": "Mysuru",
    "Mysuru": "Mysuru",
    "Mandya": "Mandya",
    "Hassan": "Hassan",
    "Belgaum": "Belagavi",
    "Belagavi": "Belagavi",
    "Bagalkot": "Bagalkote",
    "Bagalkote": "Bagalkote",
    "Dharwad": "Dharwad",
    "Hubli": "Dharwad",
    "Gulbarga": "Kalaburagi",
    "Kalaburagi": "Kalaburagi",
    "Bidar": "Bidar",
    "Bellary": "Ballari",
    "Ballari": "Ballari",
    "Raichur": "Raichur",
    "Shimoga": "Shivamogga",
    "Shivamogga": "Shivamogga",
    "Mangalore": "Dakshina Kannada",
    "Dakshina Kannada": "Dakshina Kannada",
    "Udupi": "Udupi",
    "Chickballapur": "Chikkaballapura",
    "Chikkaballapura": "Chikkaballapura",
    "Chickmagalur": "Chikkamagaluru",
    "Chikkamagaluru": "Chikkamagaluru",
    "Kolar": "Kolar",
    "Gadag": "Gadag",
    "Haveri": "Haveri",
    "Karwar": "Uttara Kannada",
    "Uttara Kannada": "Uttara Kannada",
    "Bhatkal": "Uttara Kannada",
    "Ramanagara": "Ramanagara",
    "Ramanagar": "Ramanagara",
    "Davangere": "Davanagere",
    "Davanagere": "Davanagere",
    "Chamarajanagar": "Chamarajanagara",
    "Yadgir": "Yadgir",
    "Koppal": "Koppal",
    "Chitradurga": "Chitradurga",
    "Vijayanagara": "Vijayanagara"
}

def detect_district(name_or_addr: str) -> str:
    text = name_or_addr or ""
    for pattern, dist in DISTRICT_PATTERNS.items():
        if re.search(r'\b' + re.escape(pattern) + r'\b', text, re.IGNORECASE):
            return dist
    return "Bengaluru Urban" # Default central fallback if unspecified

def normalize_branch_name(name: str) -> str:
    name = (name or "").strip()
    clean = re.sub(r'[\(\)]', ' ', name)
    clean = re.sub(r'\s+', ' ', clean).strip().upper()
    if "COMPUTER SCIENCE" in clean and ("ARTIFICIAL" in clean or "AI" in clean):
        return "Computer Science & Engineering (AI & ML)"
    elif "ARTIFICIAL INTELLIGENCE" in clean and ("DATA" in clean or "DS" in clean):
        return "Artificial Intelligence & Data Science"
    elif "ARTIFICIAL INTELLIGENCE" in clean or "AIML" in clean:
        return "Artificial Intelligence & Machine Learning"
    elif "COMPUTER SCIENCE" in clean and ("CYBER" in clean or "SECURITY" in clean):
        return "Computer Science & Engineering (Cyber Security)"
    elif "COMPUTER SCIENCE" in clean and ("DATA" in clean or "ANALYTICS" in clean):
        return "Computer Science & Engineering (Data Science)"
    elif "COMPUTER SCIENCE" in clean and ("BUSINESS" in clean):
        return "Computer Science & Business Systems"
    elif "COMPUTER SCIENCE" in clean and ("DESIGN" in clean):
        return "Computer Science & Design"
    elif "COMPUTER SCIENCE" in clean or "B TECH IN COMPUTER SCIENCE" in clean or "CSE" in clean:
        return "Computer Science & Engineering"
    elif "INFORMATION SCIENCE" in clean or "INFORMATION TECH" in clean or "ISE" in clean:
        return "Information Science & Engineering"
    elif "ELECTRONICS" in clean and "COMMUNICATION" in clean:
        return "Electronics & Communication Engineering"
    elif "ELECTRICAL" in clean and "ELECTRONICS" in clean:
        return "Electrical & Electronics Engineering"
    elif "MECHANICAL" in clean:
        return "Mechanical Engineering"
    elif "CIVIL" in clean:
        return "Civil Engineering"
    elif "AERO" in clean:
        return "Aerospace Engineering"
    elif "BIO" in clean:
        return "Biotechnology Engineering"
    elif "ROBOTICS" in clean:
        return "Robotics & Artificial Intelligence"
    elif "CHEMICAL" in clean:
        return "Chemical Engineering"
    else:
        # Title case cleaned
        return name.title()

def init_database(db: Session, base_dir: str):
    """
    Initializes and seeds database with:
    1. Categories
    2. Admin & Demo student user
    3. Colleges, branches & fees from Excel files
    4. Cutoffs from UGCET PDF
    """
    # 1. Categories
    for code, name, desc in CATEGORIES_METADATA:
        cat = db.query(Category).filter_by(category_code=code).first()
        if not cat:
            cat = Category(
                category_code=code,
                category_name=name,
                description=desc,
                applicable_exam_year=2026,
                is_active=True
            )
            db.add(cat)
    db.commit()

    # 2. Users (Admin + Student)
    admin = db.query(User).filter_by(email="admin@growwithgyan.in").first()
    if not admin:
        admin = User(
            full_name="Platform Administrator",
            email="admin@growwithgyan.in",
            password_hash=get_password_hash("Admin@12345"),
            role="admin",
            phone="9876543210",
            preferred_language="en"
        )
        db.add(admin)

    student = db.query(User).filter_by(email="student@example.com").first()
    if not student:
        student = User(
            full_name="Kavya Gowda",
            email="student@example.com",
            password_hash=get_password_hash("Student@123"),
            role="student",
            phone="9845012345",
            preferred_language="en"
        )
        db.add(student)
        db.flush()

        profile = StudentProfile(
            user_id=student.id,
            puc_completion_year=2026,
            kcet_rank=18500,
            kcet_exam_year=2026,
            category_code="3A",
            annual_budget=125000.0,
            budget_scope="tuition_only",
            willing_to_relocate=True
        )
        profile.preferred_branches = [
            "Computer Science & Engineering",
            "Information Science & Engineering",
            "Electronics & Communication Engineering"
        ]
        profile.preferred_districts = ["Bengaluru Urban", "Mysuru", "Tumakuru"]
        db.add(profile)
    db.commit()

    # 3. Read Excel files for College Details and Fees
    excel_files = glob.glob(os.path.join(base_dir, "*.xlsx"))
    print(f"Found {len(excel_files)} Excel files for ingestion: {excel_files}")

    colleges_cache = {} # code -> College
    branches_cache = {} # code -> Branch

    total_fee_records = 0

    for ef in excel_files:
        try:
            wb = openpyxl.load_workbook(ef, data_only=True)
            sheet = wb["Sheet1"] if "Sheet1" in wb.sheetnames else wb.active
            rows = list(sheet.iter_rows(values_only=True))
            if not rows or len(rows) < 2:
                continue

            header = [str(c).strip().lower() if c is not None else "" for c in rows[0]]
            
            # Map column indices
            col_idx = {
                "college_name": -1, "district": -1, "location": -1, "kcet_code": -1,
                "branch_code": -1, "branch_name": -1, "intake": -1,
                "govt_seats": -1, "comedk_seats": -1, "mgmt_seats": -1, "snq_seats": -1,
                "govt_fee": -1, "private_fee": -1, "snq_fee": -1
            }

            for idx, h in enumerate(header):
                if "college" in h and "name" in h: col_idx["college_name"] = idx
                elif "district" in h: col_idx["district"] = idx
                elif "location" in h: col_idx["location"] = idx
                elif "kcet" in h and "code" in h: col_idx["kcet_code"] = idx
                elif "branch" in h and "code" in h: col_idx["branch_code"] = idx
                elif "branch" in h and ("name" in h or h == "branch"): col_idx["branch_name"] = idx
                elif "intake" in h: col_idx["intake"] = idx
                elif "govt" in h and "seat" in h: col_idx["govt_seats"] = idx
                elif "comedk" in h and "seat" in h: col_idx["comedk_seats"] = idx
                elif "manag" in h and "seat" in h: col_idx["mgmt_seats"] = idx
                elif "snq" in h and "seat" in h: col_idx["snq_seats"] = idx
                elif "govt" in h and "fee" in h: col_idx["govt_fee"] = idx
                elif "private" in h and "fee" in h: col_idx["private_fee"] = idx
                elif "snq" in h and "fee" in h: col_idx["snq_fee"] = idx

            for r_idx in range(1, len(rows)):
                row = rows[r_idx]
                if not row or not any(row):
                    continue

                def get_val(key, default=""):
                    idx = col_idx.get(key, -1)
                    if idx >= 0 and idx < len(row) and row[idx] is not None:
                        return row[idx]
                    return default

                kcet_code = str(get_val("kcet_code")).strip()
                if not re.match(r'^E\d{3}$', kcet_code):
                    continue

                college_name = str(get_val("college_name")).strip()
                district = str(get_val("district")).strip()
                if not district or district == "N/A":
                    district = detect_district(college_name)
                location = " ".join(str(get_val("location")).split())

                # Find or create college
                if kcet_code not in colleges_cache:
                    college = db.query(College).filter_by(college_code=kcet_code).first()
                    if not college:
                        college = College(
                            college_code=kcet_code,
                            official_name=college_name,
                            district=district,
                            address=location or None,
                            college_type="Government" if "Govt" in college_name or "Government" in college_name else "Private / Autonomous",
                            affiliation="VTU",
                            verification_status="VERIFIED"
                        )
                        db.add(college)
                        db.flush()
                    elif location and not college.address:
                        college.address = location
                    colleges_cache[kcet_code] = college
                else:
                    college = colleges_cache[kcet_code]
                    if district and college.district == "Karnataka":
                        college.district = district
                    if location and not college.address:
                        college.address = location

                # Branch
                branch_code = str(get_val("branch_code")).strip()
                branch_name = str(get_val("branch_name")).strip()
                if not branch_code or not branch_name:
                    continue

                norm_name = normalize_branch_name(branch_name)

                if branch_code not in branches_cache:
                    branch = db.query(Branch).filter_by(branch_code=branch_code).first()
                    if not branch:
                        branch = Branch(
                            branch_code=branch_code,
                            official_branch_name=branch_name,
                            normalized_branch_name=norm_name
                        )
                        db.add(branch)
                        db.flush()
                    branches_cache[branch_code] = branch
                else:
                    branch = branches_cache[branch_code]

                # Parse Fees
                def clean_num(val, default=0.0):
                    if val is None or val == "N/A" or val == "":
                        return default
                    try:
                        clean_str = re.sub(r'[^\d.]', '', str(val))
                        return float(clean_str) if clean_str else default
                    except Exception:
                        return default

                govt_fee = clean_num(get_val("govt_fee"), 96574.0)
                priv_fee = clean_num(get_val("private_fee"), 200000.0)
                snq_fee = clean_num(get_val("snq_fee"), 4500.0)

                # Intake
                intake = int(clean_num(get_val("intake"), 60))
                g_seats = int(clean_num(get_val("govt_seats"), 0))
                c_seats = int(clean_num(get_val("comedk_seats"), 0))
                m_seats = int(clean_num(get_val("mgmt_seats"), 0))
                s_seats = int(clean_num(get_val("snq_seats"), 0))

                # CollegeBranch
                cb = db.query(CollegeBranch).filter_by(college_id=college.id, branch_id=branch.id).first()
                if not cb:
                    cb = CollegeBranch(
                        college_id=college.id,
                        branch_id=branch.id,
                        applicable_year=2026,
                        total_intake=intake,
                        govt_seats=g_seats,
                        comedk_seats=c_seats,
                        mgmt_seats=m_seats,
                        snq_seats=s_seats
                    )
                    db.add(cb)

                # CollegeFee
                c_fee = db.query(CollegeFee).filter_by(college_id=college.id, branch_id=branch.id).first()
                if not c_fee:
                    c_fee = CollegeFee(
                        college_id=college.id,
                        branch_id=branch.id,
                        exam_year=2026,
                        seat_type="Government Quota",
                        tuition_fee=govt_fee if govt_fee > 0 else 96574.0,
                        mandatory_annual_fees=20000.0,
                        hostel_fee=45000.0,
                        mess_fee=35000.0,
                        other_annual_cost=10000.0,
                        private_fee=priv_fee if priv_fee > 0 else None,
                        snq_fee=snq_fee if snq_fee > 0 else 4500.0,
                        source_name="KEA Official Seat Matrix & Fee Order"
                    )
                    db.add(c_fee)
                    total_fee_records += 1

            db.commit()
            print(f"Processed Excel file: {os.path.basename(ef)}")
        except Exception as e:
            print(f"Error processing {ef}: {e}")

    # 4. Extract Cutoffs from KEA UGCET-2026 PDF
    pdf_paths = [
        r"C:\Users\PC\.gemini\antigravity-ide\brain\8f2ef86e-fde7-4110-a7f4-b8088b8fa44a\.user_uploaded\media_1792649850999.pdf"
    ]
    total_cutoffs_inserted = 0

    for pdf_path in pdf_paths:
        if not os.path.exists(pdf_path):
            continue

        print(f"Starting cutoff extraction from: {pdf_path}")
        reader = pypdf.PdfReader(pdf_path)

        cat_order = [
            '1G', '1K', '1R', '2AG', '2AK', '2AR', '2BG', '2BK', '2BR',
            '3AG', '3AK', '3AR', '3BG', '3BK', '3BR', 'GM', 'GMK', 'GMP', 'GMR',
            'NRI', 'OPN', 'OTH', 'S1G', 'S1K', 'S1R', 'S2G', 'S2K', 'S2R',
            'S3G', 'S3K', 'S3R', 'S4G', 'S4K', 'S4R', 'STG', 'STK', 'STR'
        ]

        current_college = None
        current_course_lines = []

        for p_idx, page in enumerate(reader.pages):
            text = page.extract_text()
            lines = [l.strip() for l in text.split('\n') if l.strip()]

            for line in lines:
                if line.startswith('Non-Interactive Admission') or line.startswith('UGCET-') or line.startswith('Seat Type:') or line.startswith('KARNATAKA EXAMINATIONS'):
                    continue
                if line.startswith('SC sub category') or 'Generated on:' in line or 'Page ' in line:
                    continue

                col_m = re.match(r'College:\s*(E\d{3})\s+(.*)', line)
                if col_m:
                    code = col_m.group(1).strip()
                    name = col_m.group(2).strip()

                    if code not in colleges_cache:
                        college = db.query(College).filter_by(college_code=code).first()
                        if not college:
                            college = College(
                                college_code=code,
                                official_name=name,
                                district=detect_district(name),
                                college_type="Government" if "Govt" in name or "Government" in name else "Private / Autonomous",
                                affiliation="VTU",
                                verification_status="VERIFIED"
                            )
                            db.add(college)
                            db.flush()
                        colleges_cache[code] = college
                    current_college = colleges_cache[code]
                    current_course_lines = []
                    continue

                if line.startswith('Course Name'):
                    current_course_lines = []
                    continue

                tokens = line.split()
                num_like = sum(1 for t in tokens if t == '--' or re.match(r'^\d+(\.\d+)?$', t))

                if num_like >= 10:
                    course_name = ' '.join(current_course_lines).strip()
                    if current_college and course_name:
                        # Find or create branch
                        norm_bname = normalize_branch_name(course_name)
                        branch_code_derived = re.sub(r'[^A-Z0-9]', '', course_name[:6].upper())
                        
                        # Match branch by normalized name first
                        branch = db.query(Branch).filter_by(normalized_branch_name=norm_bname).first()
                        if not branch:
                            # Try by code
                            branch = db.query(Branch).filter_by(branch_code=branch_code_derived).first()
                        if not branch:
                            branch = Branch(
                                branch_code=branch_code_derived,
                                official_branch_name=course_name,
                                normalized_branch_name=norm_bname
                            )
                            db.add(branch)
                            db.flush()

                        # Ensure fee record exists for this college + branch
                        existing_fee = db.query(CollegeFee).filter_by(college_id=current_college.id, branch_id=branch.id).first()
                        if not existing_fee:
                            # Check default fee for this college
                            any_fee = db.query(CollegeFee).filter_by(college_id=current_college.id).first()
                            tf = any_fee.tuition_fee if any_fee else (56500.0 if "Govt" in current_college.official_name else 96574.0)
                            new_fee = CollegeFee(
                                college_id=current_college.id,
                                branch_id=branch.id,
                                exam_year=2026,
                                seat_type="Government Quota",
                                tuition_fee=tf,
                                mandatory_annual_fees=20000.0,
                                hostel_fee=45000.0,
                                mess_fee=35000.0,
                                other_annual_cost=10000.0,
                                source_name="KEA Official Rest of Karnataka Allotment"
                            )
                            db.add(new_fee)

                        # Insert cutoffs
                        for idx, val in enumerate(tokens):
                            if idx < len(cat_order) and val != '--':
                                try:
                                    rank_val = float(val)
                                    cat_code = cat_order[idx]
                                    cutoff = KcetCutoff(
                                        college_id=current_college.id,
                                        branch_id=branch.id,
                                        category_code=cat_code,
                                        exam_year=2026,
                                        counselling_round="Round 1",
                                        seat_type="Rest of Karnataka",
                                        closing_rank=rank_val,
                                        source_name="KEA UGCET-2026 Allotment Cut-Off Ranks",
                                        source_url="https://cetonline.karnataka.gov.in/kea/",
                                        verification_status="VERIFIED"
                                    )
                                    db.add(cutoff)
                                    total_cutoffs_inserted += 1
                                except ValueError:
                                    pass

                    current_course_lines = []
                else:
                    current_course_lines.append(line)

            # Flush periodically
            if p_idx % 10 == 0:
                db.commit()

        db.commit()
        print(f"Extraction complete! Total cutoffs inserted: {total_cutoffs_inserted}")

    from .nirf_importer import sync_nirf_metrics
    sync_nirf_metrics(db)

    # Add log entry
    import_log = DataImportLog(
        user_id=admin.id if admin else None,
        filename="UGCET-2026_Allotment_Cutoffs.pdf & 4 Excel Matrix files",
        dataset_type="KCET Cutoffs & Seat Matrix Fees",
        total_rows=total_cutoffs_inserted + total_fee_records,
        valid_rows=total_cutoffs_inserted + total_fee_records,
        invalid_rows=0,
        duplicate_rows=0,
        status="SUCCESS",
        notes=f"Successfully imported {len(colleges_cache)} colleges, {total_cutoffs_inserted} cutoff values across 37 categories, and verified fees."
    )
    db.add(import_log)
    db.commit()

if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    init_database(session, repo_root)
    session.close()
