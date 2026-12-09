import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)


def test_chatbot_database_grounded_queries():
    # 1. Historical cutoff lookup (with DB location & tuition)
    res = client.post("/api/chat", json={"message": "What is the cutoff for E001 UVCE?"})
    assert res.status_code == 200
    data = res.json()
    assert "University of Visvesvaraya College of Engineering" in data["reply"]
    assert "Closing Rank" in data["reply"]
    assert "K. R. Circle" in data["reply"]
    assert data["intent"] == "college_cutoff_lookup"
    assert data["source_mode"] == "database"

    # 2. Follow-up context ("Where is it located?" using same conversation_id)
    cid = "test-context-follow-up"
    r1 = client.post("/api/chat", json={"message": "What is the cutoff for E003?", "conversation_id": cid})
    assert r1.status_code == 200
    r2 = client.post("/api/chat", json={"message": "Where is it located?", "conversation_id": cid})
    assert r2.status_code == 200
    assert "Bull Temple Road" in r2.json()["reply"]

    # 3. Lowest fee from DB
    fee_res = client.post("/api/chat", json={"message": "What are the college types and lowest fee?"})
    assert fee_res.status_code == 200
    assert "40,000" in fee_res.json()["reply"]
    assert "E279" in fee_res.json()["reply"]

    # 4. Category code lookup from DB
    cat_res = client.post("/api/chat", json={"message": "What does 2AG category mean?"})
    assert cat_res.status_code == 200
    assert "Category 2A General" in cat_res.json()["reply"]

    # 5. Rank lookup from DB
    rank_res = client.post("/api/chat", json={"message": "What colleges can I get for rank 15000 in GM?"})
    assert rank_res.status_code == 200
    assert rank_res.json()["intent"] == "rank_lookup"
    assert "Closing Rank" in rank_res.json()["reply"]

    # 6. Best college query with typos ("collage" + "bengluru") must NOT false-match E104!
    best_res = client.post("/api/chat", json={"message": "tell me best collage in bengluru"})
    assert best_res.status_code == 200
    bdata = best_res.json()
    assert bdata["intent"] == "best_colleges_lookup"
    assert bdata["source_mode"] == "database"
    assert "E005" in bdata["reply"]
    assert "E104" not in bdata["reply"]

    # 7. Mysuru query must NOT include Bengaluru colleges on "Mysore Road"
    mys_res = client.post("/api/chat", json={"message": "top colleges in mysuru"})
    assert mys_res.status_code == 200
    assert "E005" not in mys_res.json()["reply"]
    assert "E021" in mys_res.json()["reply"]


def test_chatbot_smart_hybrid_general_ai_queries():
    # 1. Greeting
    g = client.post("/api/chat", json={"message": "Hello! How are you?"})
    assert g.status_code == 200
    assert g.json()["source_mode"] == "general_ai"
    assert "could not verify" not in g.json()["reply"].lower()

    # 2. Branch difference
    bd = client.post("/api/chat", json={"message": "What is the difference between CSE and ECE?"})
    assert bd.status_code == 200
    assert "Computer Science" in bd.json()["reply"]
    assert "Electronics & Communication" in bd.json()["reply"]
    assert bd.json()["intent"] == "branch_difference"

    # 3. Programming / technical query
    py_res = client.post("/api/chat", json={"message": "How do I start learning Python and DSA?"})
    assert py_res.status_code == 200
    assert py_res.json()["source_mode"] == "general_ai"
    assert "Python" in py_res.json()["reply"]
    assert "could not verify" not in py_res.json()["reply"].lower()

    # 4. General non-college question (never displays DB failure refusal)
    wx = client.post("/api/chat", json={"message": "Can you tell me the weather in Tokyo?"})
    assert wx.status_code == 200
    assert "could not verify" not in wx.json()["reply"].lower()
    assert wx.json()["source_mode"] == "general_ai"

    # 5. Hybrid college + unpopulated field (shares verified college info without fabricating placement stats)
    hyb = client.post("/api/chat", json={"message": "What is the average placement package of E001?"})
    assert hyb.status_code == 200
    assert hyb.json()["source_mode"] == "hybrid"
    assert "University of Visvesvaraya College of Engineering" in hyb.json()["reply"]

    # 6. Kannada general query
    kn = client.post("/api/chat", json={"message": "ನಮಸ್ಕಾರ", "language": "kn"})
    assert kn.status_code == 200
    assert "ನಮಸ್ಕಾರ" in kn.json()["reply"]


def test_chatbot_groq_pydantic_hybrid_and_validation_fallback(monkeypatch):
    import json
    import httpx

    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    captured_prompts = []

    class _DummyResponse:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def _valid_groq_post(url, headers=None, json=None, timeout=None):
        captured_prompts.append(json["messages"])
        system_msg = json["messages"][0]["content"]
        if "Verified Database Context:" in system_msg and "E001" in system_msg:
            out = {
                "intent": "hybrid_college_advice",
                "reply": "Pydantic-validated hybrid advice for E001 UVCE using verified database cutoffs.",
                "suggested_questions": ["What are the fees for E001?"],
            }
        else:
            out = {
                "intent": "general_ai",
                "reply": "Pydantic-validated Groq explanation for binary search trees.",
                "suggested_questions": ["Show Python BST code"],
            }
        return _DummyResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(out)}}]})

    monkeypatch.setattr(httpx, "post", _valid_groq_post)

    # 1. General AI query via Groq + Pydantic
    cid = "test-groq-pydantic"
    gen = client.post("/api/chat", json={"message": "Explain binary search trees clearly", "conversation_id": cid})
    assert gen.status_code == 200
    assert gen.json()["reply"] == "Pydantic-validated Groq explanation for binary search trees."
    assert gen.json()["source_mode"] == "general_ai"

    # 2. Hybrid DB + Groq college advice query
    hyb = client.post("/api/chat", json={"message": "Give career advice and review for E001 UVCE", "conversation_id": cid})
    assert hyb.status_code == 200
    assert hyb.json()["source_mode"] == "hybrid"
    assert hyb.json()["grounded_data"]["college_code"] == "E001"
    assert "Pydantic-validated hybrid advice for E001 UVCE" in hyb.json()["reply"]
    assert "Visvesvaraya" in captured_prompts[-1][0]["content"]

    # 3. Malformed Groq JSON safely fails Pydantic validation -> falls back locally
    def _broken_groq_post(url, headers=None, json=None, timeout=None):
        return _DummyResponse(200, {"choices": [{"message": {"content": "not valid json"}}]})

    monkeypatch.setattr(httpx, "post", _broken_groq_post)
    fb = client.post("/api/chat", json={"message": "How do I start learning Python and DSA?", "conversation_id": cid})
    assert fb.status_code == 200
    assert fb.json()["source_mode"] == "general_ai"
    assert "Python" in fb.json()["reply"]


def test_chatbot_e014_management_fee_followup_no_false_match():
    cid = "test-e014-followup"
    r1 = client.post("/api/chat", json={"message": "what is the cut off E014", "conversation_id": cid})
    assert r1.status_code == 200
    d1 = r1.json()
    assert "S J C Institute of Technology" in d1["reply"]
    assert "E014" in d1["reply"]
    # Should not repeat identical (Aerospace Engineering (GM)) lines
    assert d1["reply"].count("Aerospace Engineering** (GM)") <= 1

    # Follow-up mentioning "management fee" must stay on E014 (NOT jump to Ballari ... & Management E075)
    r2 = client.post("/api/chat", json={"message": "what adout management fee", "conversation_id": cid})
    assert r2.status_code == 200
    d2 = r2.json()
    assert "S J C Institute of Technology" in d2["reply"]
    assert "E014" in d2["reply"]
    assert "E075" not in d2["reply"]
    assert "220,000" in d2["reply"]


def test_chatbot_dataset_training_capabilities():
    # 1. In-chat college comparison table (E001 vs E003)
    cmp_res = client.post("/api/chat", json={"message": "Compare E001 and E003", "conversation_id": "train-1"})
    assert cmp_res.status_code == 200
    cdata = cmp_res.json()
    assert cdata["intent"] == "college_comparison"
    assert cdata["source_mode"] == "database"
    assert "E001" in cdata["reply"] and "E003" in cdata["reply"]

    # 2. Combined Rank + Category + Budget lookup ("rank 38000 in 3AG under 120000")
    rk = client.post("/api/chat", json={"message": "Colleges for rank 38000 in 3AG under 120000", "conversation_id": "train-2"})
    assert rk.status_code == 200
    assert rk.json()["intent"] == "rank_lookup"
    assert "120,000" in rk.json()["reply"]

    # 3. Dataset overview / Round 1 verification
    ds = client.post("/api/chat", json={"message": "How many colleges and cutoffs are in the dataset? Do you have Round 2?", "conversation_id": "train-3"})
    assert ds.status_code == 200
    assert ds.json()["intent"] == "dataset_overview"
    assert "242" in ds.json()["reply"]
    assert "20,664" in ds.json()["reply"]
    assert "Round 1" in ds.json()["reply"]

    # 4. Quota-specific lookup (SNQ seats) & E014 fee separation (no 500k mislabeled as SNQ!)
    snq_q = client.post("/api/chat", json={"message": "Which colleges have SNQ seats for CS?", "conversation_id": "train-4"})
    assert snq_q.status_code == 200
    assert snq_q.json()["intent"] == "quota_colleges_lookup"
    assert "SNQ" in snq_q.json()["reply"]

    e014_fee = client.post("/api/chat", json={"message": "What is the management fee for E014?", "conversation_id": "train-5"})
    assert e014_fee.status_code == 200
    assert "S J C Institute of Technology" in e014_fee.json()["reply"]
    assert "SNQ Quota Tuition Waiver" not in e014_fee.json()["reply"]
    assert "150,000" in e014_fee.json()["reply"]

    # 5. Effective district resolution (Gadag includes E291 Naragund)
    gdg = client.post("/api/chat", json={"message": "Show colleges in Gadag", "conversation_id": "train-6"})
    assert gdg.status_code == 200
    assert "E291" in gdg.json()["reply"]


def test_chatbot_nirf_placement_and_salary_training():
    # 1. Specific college placement + NIRF rank + median salary lookup (MSRIT E006)
    res = client.post("/api/chat", json={"message": "What is the placement and NIRF rank for E006?", "conversation_id": "nirf-1"})
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "college_placement_lookup"
    assert data["source_mode"] == "database"
    assert "#75" in data["reply"]
    assert "73.2%" in data["reply"]
    assert "7.50 LPA" in data["reply"]

    # 2. Acronym + typo + follow-up placement lookup (RVCE)
    rv1 = client.post("/api/chat", json={"message": "Where is RVCE?", "conversation_id": "nirf-follow"})
    assert rv1.status_code == 200
    rv2 = client.post("/api/chat", json={"message": "what adout placment medain sallery?", "conversation_id": "nirf-follow"})
    assert rv2.status_code == 200
    assert "71.1%" in rv2.json()["reply"]
    assert "10.00 LPA" in rv2.json()["reply"]

    # 3. Placement leaderboard lookup
    top_p = client.post("/api/chat", json={"message": "Which colleges have the highest median salary?", "conversation_id": "nirf-top"})
    assert top_p.status_code == 200
    assert top_p.json()["intent"] == "placement_leaderboard_lookup"
    assert "13.05 LPA" in top_p.json()["reply"]
    assert "10.00 LPA" in top_p.json()["reply"]

    # 4. Career roadmap query must still route to career prep, not leaderboard
    prep = client.post("/api/chat", json={"message": "How to prepare for engineering placements?", "conversation_id": "nirf-prep"})
    assert prep.status_code == 200
    assert prep.json()["intent"] != "placement_leaderboard_lookup"
