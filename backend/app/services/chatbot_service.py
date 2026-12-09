import os
import re
from typing import Optional, Dict, Any, List, Tuple
import httpx
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, or_
from ..models import (
    College, Branch, CollegeBranch, KcetCutoff, CollegeFee, Category,
    RecommendationRun, RecommendationItem, StudentProfile, ChatMessage
)
from ..schemas.schemas import ChatResponse
from .recommendation_engine import get_matching_categories, RecommendationEngine
from .groq_service import GroqStructuredService


class ChatbotService:
    """
    Smart Hybrid AI Assistant for Grow With Gyan.
    Combines:
      1. Grow With Gyan Database (verified KEA cutoffs, fees, locations, branches, categories, recommendations)
      2. General AI Knowledge (optional live LLM when API key is configured + built-in technical,
         programming, educational, KCET counselling, career guidance, and conversational knowledge base)
      3. Per-conversation context tracking for natural follow-up questions.
    """

    # In-memory context cache keyed by "{user_id or 'anon'}:{conversation_id}"
    _SESSION_CONTEXT: Dict[str, Dict[str, Any]] = {}

    COLLEGE_STOPWORDS = {
        "college", "colleges", "collage", "collages", "institute", "institution", "institutions",
        "engineering", "technology", "tech", "science", "sciences", "university",
        "school", "academy", "campus", "constituent", "autonomous", "aided",
        "unaided", "govt", "government", "of", "and", "the", "in", "for", "at",
        "on", "to", "sri", "shri", "smt", "dr", "bangalore", "bengaluru",
        "karnataka", "mysore", "mysuru", "tumkur", "tumakuru", "belgaum",
        "belagavi", "mangalore", "mangaluru", "hassan", "bidar", "dharwad", "hubli", "hubballi",
        "gadag", "mandya", "bellary", "ballari", "raichur", "udupi", "kolar", "koppal", "haveri",
        "davanagere", "davangere", "chitradurga", "gulbarga", "kalaburagi", "bijapur", "vijayapura",
        "shimoga", "shivamogga", "chikkamagaluru", "chickmagalur", "chikkaballapura", "chickballapur",
        "ramanagara", "chamarajanagar", "yadgir", "vijayanagara", "karwar", "bhatkal", "dakshina",
        "uttara", "kannada", "rural", "urban", "road", "post", "nagar", "district", "layout",
        "india", "trust", "educational", "education", "society", "group", "private", "vtu",
        "management", "research", "studies", "study", "arts", "commerce", "center", "centre",
        "best", "top", "good", "great", "famous", "popular", "new", "old",
        "south", "north", "east", "west", "central", "main", "first", "second",
        "global", "national", "royal", "ideal", "united", "model", "modern"
    }

    TYPO_REPLACEMENTS = [
        (r"\b(?:collage|colage|clg|clge)\b", "college"),
        (r"\b(?:collages|colages|clgs)\b", "colleges"),
        (r"\b(?:adout|abou|abput)\b", "about"),
        (r"\b(?:whta|waht)\b", "what"),
        (r"\bmgmt\b", "management"),
        (r"\b(?:bengluru|banglore|bengalore|bangluru|blr)\b", "bengaluru"),
        (r"\b(?:mysor|mysure)\b", "mysuru"),
        (r"\b(?:belgam|belagum)\b", "belagavi"),
        (r"\bmanglore\b", "mangalore"),
        (r"\b(?:tumkuru|thumkur)\b", "tumakuru"),
        (r"\b(?:enginnering|enginering|engg)\b", "engineering"),
        (r"\b(?:cutof|cuttoff)\b", "cutoff"),
        (r"\bfess\b", "fees"),
        (r"\btution\b", "tuition"),
        (r"\b(?:locaton|loaction)\b", "location"),
        (r"\b(?:adres|adress)\b", "address"),
        (r"\b(?:univesity|univercity)\b", "university"),
        (r"\bbussiness\b", "business"),
        (r"\b(?:karnatka|katnataka)\b", "karnataka"),
        (r"\b(?:placment|placemnt|placments|placemnts|palcement|placeemnt)\b", "placement"),
        (r"\b(?:sallery|salry|salery)\b", "salary"),
        (r"\b(?:medain|meadian)\b", "median"),
        (r"\b(?:pakage|packge|packges)\b", "package"),
        (r"\b(?:nrif|nirff)\b", "nirf"),
    ]

    DISTRICT_SEARCH_VARIANTS = {
        "Bengaluru Urban": ["Bengaluru", "Bangalore"],
        "Mysuru": ["Mysuru", "Mysore"],
        "Belagavi": ["Belagavi", "Belgaum"],
        "Tumakuru": ["Tumakuru", "Tumkur"],
        "Kalaburagi": ["Kalaburagi", "Gulbarga"],
        "Dharwad": ["Dharwad", "Hubli", "Hubballi"],
        "Dakshina Kannada": ["Dakshina Kannada", "Mangalore", "Mangaluru"],
        "Shivamogga": ["Shivamogga", "Shimoga"],
        "Ballari": ["Ballari", "Bellary"],
        "Chikkaballapura": ["Chikkaballapura", "Chickballapur"],
        "Chikkamagaluru": ["Chikkamagaluru", "Chickmagalur"],
        "Bagalkote": ["Bagalkote", "Bagalkot"],
        "Vijayapura": ["Vijayapura", "Bijapur"],
    }

    ACRONYM_TO_CODE = {
        "uvce": "E001",
        "sksjt": "E002",
        "sksjti": "E002",
        "bmsce": "E003",
        "drait": "E004",
        "rvce": "E005",
        "msrit": "E006",
        "dsce": "E007",
        "pesu": "E009",
        "mvjce": "E011",
        "mvj": "E011",
        "smvit": "E012",
        "sirmvit": "E012",
        "sjcit": "E014",
        "ssit": "E017",
        "sjce": "E057",
        "jss": "E057",
        "jssstu": "E057",
        "bitm": "E075",
        "cmrit": "E097",
        "nhce": "E099",
        "rnsit": "E118",
        "bmsit": "E126",
        "nie": "E178",
        "dsu": "E240",
        "kletech": "E241",
        "kletu": "E241",
        "rvitm": "E275",
        "rvu": "E285",
        "pesec": "E141",
    }

    DISTRICT_ALIASES = {
        "bangalore": "Bengaluru Urban",
        "bengaluru": "Bengaluru Urban",
        "bengaluru urban": "Bengaluru Urban",
        "bangalore urban": "Bengaluru Urban",
        "mysore": "Mysuru",
        "mysuru": "Mysuru",
        "belgaum": "Belagavi",
        "belagavi": "Belagavi",
        "tumkur": "Tumakuru",
        "tumakuru": "Tumakuru",
        "gulbarga": "Kalaburagi",
        "kalaburagi": "Kalaburagi",
        "hubli": "Dharwad",
        "dharwad": "Dharwad",
        "mangalore": "Dakshina Kannada",
        "dakshina kannada": "Dakshina Kannada",
        "shimoga": "Shivamogga",
        "shivamogga": "Shivamogga",
        "bellary": "Ballari",
        "ballari": "Ballari",
        "chickballapur": "Chikkaballapura",
        "chikkaballapura": "Chikkaballapura",
        "chickmagalur": "Chikkamagaluru",
        "chikkamagaluru": "Chikkamagaluru",
        "bagalkot": "Bagalkote",
        "bagalkote": "Bagalkote",
        "bijapur": "Vijayapura",
        "vijayapura": "Vijayapura",
        "hassan": "Hassan",
        "mandya": "Mandya",
        "bidar": "Bidar",
        "raichur": "Raichur",
        "udupi": "Udupi",
        "kolar": "Kolar",
        "gadag": "Gadag",
        "haveri": "Haveri",
        "ramanagara": "Ramanagara",
        "ramanagar": "Ramanagara",
        "davanagere": "Davanagere",
        "davangere": "Davanagere",
        "chitradurga": "Chitradurga",
        "koppal": "Koppal",
        "vijayanagara": "Vijayanagara",
        "yadgir": "Yadgir",
    }

    BRANCH_PATTERNS = [
        (["cse", "computer science"], "Computer Science"),
        (["ise", "information science"], "Information Science"),
        (["aiml", "ai & ml", "ai ml", "artificial intelligence"], "Artificial Intelligence"),
        (["aids", "ai & ds", "data science"], "Data Science"),
        (["ece", "electronics and communication", "electronics & communication"], "Electronics & Communication"),
        (["eee", "electrical and electronics", "electrical & electronics"], "Electrical & Electronics"),
        (["mechanical", "mech"], "Mechanical Engineering"),
        (["civil"], "Civil Engineering"),
        (["aerospace", "aeronautical"], "Aerospace"),
        (["biotech", "biotechnology"], "Biotechnology"),
        (["cyber security", "cybersecurity"], "Cyber Security"),
        (["robotics"], "Robotics"),
    ]

    # Built-in curated general AI knowledge topics (keyword tuples -> EN & KN structured answers)
    GENERAL_KB: List[Dict[str, Any]] = [
        {
            "id": "python",
            "keywords": ["python", "ಪೈಥಾನ್"],
            "en": (
                "### Python Programming Guide\n\n"
                "**Python** is one of the easiest and most versatile programming languages, widely used in web development, data science, AI/ML, and automation.\n\n"
                "**Quick Example:**\n"
                "```python\n"
                "def greet_student(name, rank):\n"
                "    return f'Hello {name}! KCET Rank: {rank}'\n\n"
                "print(greet_student('Kavya', 12000))\n"
                "```\n\n"
                "**How to Start:**\n"
                "- Learn variables, loops (`for`/`while`), functions, lists, and dictionaries.\n"
                "- Practice small problems on HackerRank or LeetCode.\n"
                "- Build a mini-project (calculator, file organizer, or FastAPI backend like Grow With Gyan!)."
            ),
            "kn": (
                "### Python ಪ್ರೋಗ್ರಾಮಿಂಗ್ ಮಾರ್ಗದರ್ಶಿ\n\n"
                "**Python** ಕಲಿಯಲು ಅತ್ಯಂತ ಸುಲಭವಾದ ಮತ್ತು ವೆಬ್ ಅಭಿವೃದ್ಧಿ, ಡೇಟಾ ಸೈನ್ಸ್ ಹಾಗೂ AI/ML ನಲ್ಲಿ ವ್ಯಾಪಕವಾಗಿ ಬಳಸಲಾಗುವ ಭಾಷೆಯಾಗಿದೆ.\n\n"
                "**ಸರಳ ಉದಾಹರಣೆ:**\n"
                "```python\n"
                "def greet_student(name, rank):\n"
                "    return f'ನಮಸ್ಕಾರ {name}! KCET ಶ್ರೇಣಿ: {rank}'\n\n"
                "print(greet_student('ಕಾವ್ಯ', 12000))\n"
                "```\n\n"
                "**ಪ್ರಾರಂಭಿಸುವ ವಿಧಾನ:**\n"
                "- Variables, loops, functions, lists ಮತ್ತು dictionaries ಕಲಿಯಿರಿ.\n"
                "- ಪ್ರತಿದಿನ 2–3 ಸಣ್ಣ ಪ್ರೋಗ್ರಾಂಗಳನ್ನು ಅಭ್ಯಾಸ ಮಾಡಿ."
            ),
            "suggestions_en": ["How do I start learning DSA?", "Explain Object-Oriented Programming", "What is an API?"],
            "suggestions_kn": ["DSA ಕಲಿಯುವುದು ಹೇಗೆ?", "Object-Oriented Programming ಎಂದರೇನು?", "API ಎಂದರೇನು?"],
        },
        {
            "id": "dsa",
            "keywords": ["dsa", "data structure", "data structures", "algorithm", "algorithms", "leetcode", "coding interview"],
            "en": (
                "### Roadmap for Data Structures & Algorithms (DSA)\n\n"
                "DSA is the core foundation for software engineering placements and coding interviews:\n\n"
                "1. **Pick One Language:** Python, C++, or Java.\n"
                "2. **Step-by-Step Order:**\n"
                "   - Arrays, Strings & Two-Pointer technique\n"
                "   - Recursion & Hashing (HashMaps / Sets)\n"
                "   - Linked Lists, Stacks & Queues\n"
                "   - Searching & Sorting (Binary Search, Merge Sort, Quick Sort)\n"
                "   - Trees, Graphs (BFS/DFS) & Dynamic Programming\n"
                "3. **Time Complexity:** Always analyze Big-O time and space (`O(n)`, `O(log n)`).\n\n"
                "**Tip:** Consistency beats intensity — solve 1–2 problems daily rather than 15 in one day."
            ),
            "kn": (
                "### Data Structures & Algorithms (DSA) ಕಲಿಕಾ ಮಾರ್ಗಸೂಚಿ\n\n"
                "ಸಾಫ್ಟ್‌ವೇರ್ ಎಂಜಿನಿಯರಿಂಗ್ ಪ್ಲೇಸ್‌ಮೆಂಟ್‌ಗಳಿಗೆ DSA ಅತ್ಯಂತ ಮುಖ್ಯವಾಗಿದೆ:\n\n"
                "1. **ಒಂದು ಭಾಷೆ ಆಯ್ಕೆಮಾಡಿ:** Python, C++ ಅಥವಾ Java.\n"
                "2. **ಹಂತ-ಹಂತದ ಕ್ರಮ:**\n"
                "   - Arrays, Strings ಮತ್ತು Recursion\n"
                "   - Hashing, Linked Lists, Stacks ಮತ್ತು Queues\n"
                "   - Binary Search, Sorting, Trees, Graphs ಮತ್ತು Dynamic Programming\n"
                "3. **ಸಲಹೆ:** ಪ್ರತಿದಿನ 1–2 ಸಮಸ್ಯೆಗಳನ್ನು ಬಿಡಿಸುವ ಅಭ್ಯಾಸ ಬೆಳೆಸಿಕೊಳ್ಳಿ."
            ),
            "suggestions_en": ["How do I start learning Python?", "How to prepare for engineering placements?", "What is Big O notation?"],
            "suggestions_kn": ["Python ಕಲಿಯುವುದು ಹೇಗೆ?", "ಪ್ಲೇಸ್‌ಮೆಂಟ್ ತಯಾರಿ ಹೇಗೆ?", "Big-O ಎಂದರೇನು?"],
        },
        {
            "id": "oop",
            "keywords": ["oop", "object oriented", "object-oriented", "polymorphism", "inheritance", "encapsulation", "abstraction", "class and object"],
            "en": (
                "### Object-Oriented Programming (OOP) Explained Simply\n\n"
                "OOP organizes code into reusable **objects** (bundles of data + behavior) created from **classes** (blueprints).\n\n"
                "- **Encapsulation:** Wrapping data and methods together and hiding internal details.\n"
                "- **Abstraction:** Showing only essential features while hiding complex implementation.\n"
                "- **Inheritance:** Allowing a child class to reuse properties/methods of a parent class.\n"
                "- **Polymorphism:** One interface or method name behaving differently for different object types.\n\n"
                "```python\n"
                "class Student:\n"
                "    def __init__(self, name):\n"
                "        self.name = name\n"
                "    def greet(self):\n"
                "        return f'Hi, I am {self.name}'\n"
                "```"
            ),
            "kn": (
                "### Object-Oriented Programming (OOP) ಸರಳ ವಿವರಣೆ\n\n"
                "OOP ಕೋಡ್ ಅನ್ನು **Classes** (ನೀಲನಕ್ಷೆ) ಮತ್ತು **Objects** (ನೈಜ ಘಟಕಗಳು) ಆಗಿ ವಿಂಗಡಿಸುತ್ತದೆ:\n\n"
                "- **Encapsulation:** ಡೇಟಾ ಮತ್ತು ಫಂಕ್ಷನ್‌ಗಳನ್ನು ಒಂದೇ ಘಟಕದಲ್ಲಿ ಸುರಕ್ಷಿತವಾಗಿ ಇಡುವುದು.\n"
                "- **Abstraction:** ಅಗತ್ಯವಿರುವ ಮಾಹಿತಿಯನ್ನು ಮಾತ್ರ ತೋರಿಸಿ ಸಂಕೀರ್ಣ ವಿವರಗಳನ್ನು ಮರೆಮಾಡುವುದು.\n"
                "- **Inheritance:** ಪೋಷಕ ಕ್ಲಾಸ್‌ನ ಗುಣಲಕ್ಷಣಗಳನ್ನು ಮಗು ಕ್ಲಾಸ್ ಮರುಬಳಕೆ ಮಾಡುವುದು.\n"
                "- **Polymorphism:** ಒಂದೇ ಮೆಥಡ್ ಹೆಸರು ವಿಭಿನ್ನ ರೀತಿಯಲ್ಲಿ ಕಾರ್ಯನಿರ್ವಹಿಸುವುದು."
            ),
            "suggestions_en": ["Explain Python programming", "What is an API?", "Difference between SQL and NoSQL"],
            "suggestions_kn": ["Python ಬಗ್ಗೆ ತಿಳಿಸಿ", "API ಎಂದರೇನು?", "SQL ಮತ್ತು NoSQL ವ್ಯತ್ಯಾಸವೇನು?"],
        },
        {
            "id": "web_api",
            "keywords": ["react", "javascript", "typescript", "html", "css", "web dev", "web development", "frontend", "backend", "full stack", "api", "rest api", "fastapi"],
            "en": (
                "### Web Development & APIs Overview\n\n"
                "Modern web applications usually split into two parts:\n\n"
                "- **Frontend (User Interface):** Built with HTML, CSS, JavaScript/TypeScript, and frameworks like **React** to render pages in the browser.\n"
                "- **Backend (Server & Logic):** Built with Python (FastAPI/Django), Node.js, or Java (Spring Boot) to handle authentication, business logic, and database queries.\n"
                "- **API (Application Programming Interface):** The bridge (often JSON over HTTP `GET`/`POST`) allowing the frontend and backend to exchange data cleanly."
            ),
            "kn": (
                "### ವೆಬ್ ಅಭಿವೃದ್ಧಿ ಮತ್ತು API ಗಳ ಪರಿಚಯ\n\n"
                "- **Frontend (ಬಳಕೆದಾರ ಇಂಟರ್ಫೇಸ್):** HTML, CSS, JavaScript/TypeScript ಮತ್ತು **React** ಬಳಸಿ ಬ್ರೌಸರ್‌ನಲ್ಲಿ ಪುಟಗಳನ್ನು ತೋರಿಸುತ್ತದೆ.\n"
                "- **Backend (ಸರ್ವರ್ ಮತ್ತು ತರ್ಕ):** Python (FastAPI/Django), Node.js ಅಥವಾ Java ಬಳಸಿ ಡೇಟಾಬೇಸ್ ಮತ್ತು ಲಾಜಿಕ್ ನಿರ್ವಹಿಸುತ್ತದೆ.\n"
                "- **API:** Frontend ಮತ್ತು Backend ನಡುವೆ JSON/HTTP ಮೂಲಕ ಡೇಟಾ ವಿನಿಮಯ ಮಾಡುವ ಸೇತುವೆಯಾಗಿದೆ."
            ),
            "suggestions_en": ["What is SQL and DBMS?", "How do I start learning Python?", "How to prepare for placements?"],
            "suggestions_kn": ["SQL ಮತ್ತು DBMS ಎಂದರೇನು?", "Python ಕಲಿಯುವುದು ಹೇಗೆ?", "ಪ್ಲೇಸ್‌ಮೆಂಟ್ ತಯಾರಿ ಹೇಗೆ?"],
        },
        {
            "id": "sql_db",
            "keywords": ["sql", "database", "dbms", "nosql", "sqlite", "postgres", "mysql", "normalization"],
            "en": (
                "### Databases, SQL & DBMS Basics\n\n"
                "- **DBMS (Database Management System):** Software for storing, querying, and securing structured data.\n"
                "- **Relational Databases (SQL — SQLite, PostgreSQL, MySQL):** Store data in tables with rows, columns, primary keys, and foreign keys.\n"
                "- **NoSQL (MongoDB, Redis):** Store flexible documents or key-value pairs for rapid horizontal scaling.\n\n"
                "**Example SQL Query:**\n"
                "```sql\n"
                "SELECT college_code, official_name FROM colleges WHERE district = 'Mysuru';\n"
                "```"
            ),
            "kn": (
                "### ಡೇಟಾಬೇಸ್, SQL ಮತ್ತು DBMS ಮೂಲಭೂತ ಅಂಶಗಳು\n\n"
                "- **DBMS:** ಡೇಟಾವನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಸಂಗ್ರಹಿಸಲು ಮತ್ತು ಹುಡುಕಲು ಬಳಸುವ ತಂತ್ರಾಂಶ.\n"
                "- **SQL ಡೇಟಾಬೇಸ್ (SQLite, PostgreSQL, MySQL):** ಟೇಬಲ್‌ಗಳು (ಸಾಲು ಮತ್ತು ಕಾಲಂಗಳು) ಹಾಗೂ Primary/Foreign key ಗಳ ರೂಪದಲ್ಲಿ ಡೇಟಾವನ್ನು ಸಂಗ್ರಹಿಸುತ್ತದೆ.\n"
                "- **NoSQL (MongoDB, Redis):** ದಾಖಲೆಗಳು ಅಥವಾ key-value ರೂಪದಲ್ಲಿ ಡೇಟಾ ಸಂಗ್ರಹಿಸುತ್ತದೆ."
            ),
            "suggestions_en": ["What is an API?", "How do I start learning Python?", "Explain Machine Learning"],
            "suggestions_kn": ["API ಎಂದರೇನು?", "Python ಕಲಿಯುವುದು ಹೇಗೆ?", "Machine Learning ಎಂದರೇನು?"],
        },
        {
            "id": "ai_ml",
            "keywords": ["machine learning", "deep learning", "neural network", "artificial intelligence", "generative ai", "llm", "data science", "what is ai"],
            "en": (
                "### Artificial Intelligence, Machine Learning & Data Science\n\n"
                "- **Artificial Intelligence (AI):** Broad field of building smart systems that perform tasks requiring human-like reasoning.\n"
                "- **Machine Learning (ML):** Algorithms that learn patterns from historical data (e.g., Regression, Decision Trees, Random Forests).\n"
                "- **Deep Learning:** Multi-layered neural networks used for vision, speech, and language models (LLMs).\n"
                "- **Data Science:** Combines statistics, SQL/Python, data visualization, and ML to extract actionable insights."
            ),
            "kn": (
                "### ಕೃತಕ ಬುದ್ಧಿಮತ್ತೆ (AI), ಮೆಷಿನ್ ಲರ್ನಿಂಗ್ ಮತ್ತು ಡೇಟಾ ಸೈನ್ಸ್\n\n"
                "- **AI:** ಮಾನವನಂತೆ ಯೋಚಿಸುವ ಮತ್ತು ನಿರ್ಧಾರ ತೆಗೆದುಕೊಳ್ಳುವ ಸ್ಮಾರ್ಟ್ ವ್ಯವಸ್ಥೆಗಳನ್ನು ನಿರ್ಮಿಸುವ ಕ್ಷೇತ್ರ.\n"
                "- **Machine Learning (ML):** ಹಿಂದಿನ ಡೇಟಾದಿಂದ ಮಾದರಿಗಳನ್ನು ಕಲಿಯುವ ಅಲ್ಗಾರಿದಮ್‌ಗಳು.\n"
                "- **Deep Learning:** ಚಿತ್ರಗಳು, ಧ್ವನಿ ಮತ್ತು ಭಾಷೆಗಾಗಿ ಬಳಸುವ ಬಹು-ಪದರದ ನ್ಯೂರಲ್ ನೆಟ್‌ವರ್ಕ್‌ಗಳು.\n"
                "- **Data Science:** ಸಂಖ್ಯಾಶಾಸ್ತ್ರ, Python/SQL ಮತ್ತು ML ಬಳಸಿ ಡೇಟಾದಿಂದ ಉಪಯುಕ್ತ ಮಾಹಿತಿ ಪಡೆಯುವ ವಿಜ್ಞಾನ."
            ),
            "suggestions_en": ["What is the difference between CSE and AIML?", "How do I start learning Python?", "How to build a good resume?"],
            "suggestions_kn": ["CSE ಮತ್ತು AIML ನಡುವಿನ ವ್ಯತ್ಯಾಸವೇನು?", "Python ಕಲಿಯುವುದು ಹೇಗೆ?", "ಉತ್ತಮ ರೆಸ್ಯೂಮೆ ತಯಾರಿಸುವುದು ಹೇಗೆ?"],
        },
        {
            "id": "kea_counselling",
            "keywords": ["counselling", "counseling", "option entry", "mock allotment", "document verification", "choice 1", "choice 2", "choice 3", "choice 4", "second extended", "snq", "comedk"],
            "en": (
                "### KCET (KEA) Counselling & Seat Allotment Guide\n\n"
                "1. **Document Verification:** Keep your KCET application, SSLC/2nd PUC marks cards, study certificates (1st–10th for Rural/Kannada medium), and valid Caste/Income certificates ready.\n"
                "2. **Option Entry:** Order your college + branch preferences strictly from **highest priority (1)** to lower options—never place a college you don't want above one you do!\n"
                "3. **Mock Allotment:** Shows what you might get so you can reorder options before Round 1.\n"
                "4. **Post-Allotment Choices:**\n"
                "   - **Choice 1:** Satisfied — freeze seat and take admission.\n"
                "   - **Choice 2:** Hold current seat and participate in next round for higher preferences.\n"
                "   - **Choice 3:** Reject current seat and participate in next round.\n"
                "   - **Choice 4:** Exit KEA counselling completely.\n"
                "5. **SNQ Quota:** Supernumerary Quota (up to 5% extra seats) offers heavily reduced tuition for eligible Karnataka families meeting the government income threshold."
            ),
            "kn": (
                "### KCET (KEA) ಕೌನ್ಸೆಲಿಂಗ್ ಮತ್ತು ಸೀಟು ಹಂಚಿಕೆ ಮಾರ್ಗದರ್ಶಿ\n\n"
                "1. **ದಾಖಲೆ ಪರಿಶೀಲನೆ:** KCET ಅರ್ಜಿ, SSLC/2nd PUC ಅಂಕಪಟ್ಟಿಗಳು, ವ್ಯಾಸಂಗ ಪ್ರಮಾಣಪತ್ರಗಳು (ಗ್ರಾಮೀಣ/ಕನ್ನಡ ಮಾಧ್ಯಮಕ್ಕೆ 1–10ನೇ ತರಗತಿ) ಹಾಗೂ ಮಾನ್ಯ ಜಾತಿ/ಆದಾಯ ಪ್ರಮಾಣಪತ್ರಗಳನ್ನು ಸಿದ್ಧವಾಗಿಡಿ.\n"
                "2. **ಆಪ್ಷನ್ ಎಂಟ್ರಿ (Option Entry):** ನಿಮ್ಮ ಅತ್ಯಂತ ಆದ್ಯತೆಯ ಕಾಲೇಜು + ವಿಭಾಗವನ್ನು **ಮೊದಲ ಸ್ಥಾನದಲ್ಲಿ (1)** ಇರಿಸಿ ಕ್ರಮವಾಗಿ ನಮೂದಿಸಿ.\n"
                "3. **ಮಾಕ್ ಹಂಚಿಕೆ (Mock Allotment):** ಸುತ್ತು 1 ಕ್ಕೆ ಮುನ್ನ ನಿಮ್ಮ ಆಯ್ಕೆಗಳ ಕ್ರಮವನ್ನು ಬದಲಿಸಲು ಇದು ಸಹಾಯ ಮಾಡುತ್ತದೆ.\n"
                "4. **ಹಂಚಿಕೆ ನಂತರದ ಆಯ್ಕೆಗಳು (Choices 1–4):**\n"
                "   - **Choice 1:** ತೃಪ್ತಿ — ಸೀಟನ್ನು ದೃಢೀಕರಿಸಿ ಪ್ರವೇಶ ಪಡೆಯಿರಿ.\n"
                "   - **Choice 2:** ಪ್ರಸ್ತುತ ಸೀಟನ್ನು ಕಾಯ್ದಿರಿಸಿ ಮುಂದಿನ ಸುತ್ತಿನಲ್ಲಿ ಮೇಲಿನ ಆಯ್ಕೆಗೆ ಪ್ರಯತ್ನಿಸಿ.\n"
                "   - **Choice 3:** ಪ್ರಸ್ತುತ ಸೀಟನ್ನು ಬಿಟ್ಟು ಮುಂದಿನ ಸುತ್ತಿನಲ್ಲಿ ಭಾಗವಹಿಸಿ.\n"
                "   - **Choice 4:** ಕೌನ್ಸೆಲಿಂಗ್‌ನಿಂದ ಸಂಪೂರ್ಣವಾಗಿ ಹೊರಬನ್ನಿ.\n"
                "5. **SNQ ಕೋಟಾ:** ಸರ್ಕಾರಿ ಆದಾಯ ಮಿತಿಯೊಳಗಿರುವ ಅರ್ಹ ಕುಟುಂಬಗಳಿಗೆ ಕಡಿಮೆ ಬೋಧನಾ ಶುಲ್ಕದಲ್ಲಿ 5% ಹೆಚ್ಚುವರಿ ಸೀಟುಗಳು ಲಭ್ಯ."
            ),
            "suggestions_en": ["What does a historical closing rank mean?", "What is the cutoff for E001 UVCE?", "Which colleges have the lowest tuition fee?"],
            "suggestions_kn": ["ಐತಿಹಾಸಿಕ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ ಎಂದರೇನು?", "E001 UVCE ಕಟ್-ಆಫ್ ಎಷ್ಟು?", "ಕಡಿಮೆ ಶುಲ್ಕದ ಕಾಲೇಜುಗಳು ಯಾವುವು?"],
        },
        {
            "id": "career_placement",
            "keywords": ["career", "placement", "placements", "job", "jobs", "internship", "internships", "resume", "interview", "scope", "future", "gate", "mtech", "mba", "higher studies", "study tips", "1st year"],
            "en": (
                "### Engineering Career, Placement & Study Roadmap\n\n"
                "Whether you choose CSE, ECE, Mechanical, or Civil, your career growth depends heavily on skills and projects:\n\n"
                "- **1st–2nd Year:** Master one programming language (Python/C++/Java), core math, and fundamental engineering subjects; join technical clubs.\n"
                "- **3rd Year:** Practice DSA + problem solving, build 2–3 real full-stack/hardware/core projects, and apply for summer internships.\n"
                "- **4th Year:** Prepare for campus placements (aptitude + technical + HR interviews) or higher studies (**GATE** for M.Tech/PSUs, **CAT** for MBA, **GRE** for MS).\n"
                "- **Resume Tip:** Highlight measurable projects, GitHub links, and internships rather than just listing buzzwords."
            ),
            "kn": (
                "### ಎಂಜಿನಿಯರಿಂಗ್ ವೃತ್ತಿ, ಪ್ಲೇಸ್‌ಮೆಂಟ್ ಮತ್ತು ಅಧ್ಯಯನ ಮಾರ್ಗಸೂಚಿ\n\n"
                "ನೀವು ಯಾವುದೇ ವಿಭಾಗವನ್ನು ಆಯ್ಕೆಮಾಡಿದರೂ ನಿಮ್ಮ ಕೌಶಲ್ಯಗಳು ಮತ್ತು ಪ್ರಾಜೆಕ್ಟ್‌ಗಳು ಅತ್ಯಂತ ಮುಖ್ಯ:\n\n"
                "- **1–2ನೇ ವರ್ಷ:** ಒಂದು ಪ್ರೋಗ್ರಾಮಿಂಗ್ ಭಾಷೆ (Python/C++/Java) ಮತ್ತು ಮೂಲ ಎಂಜಿನಿಯರಿಂಗ್ ವಿಷಯಗಳನ್ನು ಚೆನ್ನಾಗಿ ಕಲಿಯಿರಿ.\n"
                "- **3ನೇ ವರ್ಷ:** DSA ಅಭ್ಯಾಸ ಮಾಡಿ, 2–3 ನೈಜ ಪ್ರಾಜೆಕ್ಟ್‌ಗಳನ್ನು ನಿರ್ಮಿಸಿ ಮತ್ತು ಇಂಟರ್ನ್‌ಶಿಪ್‌ಗಳಿಗೆ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ.\n"
                "- **4ನೇ ವರ್ಷ:** ಕ್ಯಾಂಪಸ್ ಪ್ಲೇಸ್‌ಮೆಂಟ್ ಅಥವಾ ಉನ್ನತ ವ್ಯಾಸಂಗಕ್ಕೆ (**GATE / CAT / GRE**) ಸಿದ್ಧರಾಗಿ."
            ),
            "suggestions_en": ["How do I start learning DSA?", "What is the difference between CSE and ECE?", "Explain KCET counselling choices"],
            "suggestions_kn": ["DSA ಕಲಿಯುವುದು ಹೇಗೆ?", "CSE ಮತ್ತು ECE ನಡುವಿನ ವ್ಯತ್ಯಾಸವೇನು?", "KCET ಕೌನ್ಸೆಲಿಂಗ್ ಆಯ್ಕೆಗಳನ್ನು ವಿವರಿಸಿ"],
        },
        {
            "id": "autonomous_vs_vtu",
            "keywords": ["autonomous", "vtu", "affiliated", "deemed", "private university"],
            "en": (
                "### Autonomous vs. VTU Affiliated vs. Private Universities\n\n"
                "- **VTU Affiliated Colleges:** Follow VTU's common syllabus, exam timetable, and evaluation.\n"
                "- **Autonomous Colleges (under VTU):** Design their own updated curriculum, conduct internal/semester exams faster, and still award a VTU degree.\n"
                "- **Private / State Universities:** Fully independent curriculum and degree-granting authority, while still offering KCET government-quota seats through KEA."
            ),
            "kn": (
                "### ಸ್ವಾಯತ್ತ (Autonomous) vs VTU ಸಂಯೋಜಿತ vs ಖಾಸಗಿ ವಿಶ್ವವಿದ್ಯಾಲಯಗಳು\n\n"
                "- **VTU ಸಂಯೋಜಿತ ಕಾಲೇಜುಗಳು:** VTU ನ ಏಕರೂಪದ ಪಠ್ಯಕ್ರಮ ಮತ್ತು ಪರೀಕ್ಷಾ ವೇಳಾಪಟ್ಟಿಯನ್ನು ಅನುಸರಿಸುತ್ತವೆ.\n"
                "- **ಸ್ವಾಯತ್ತ (Autonomous) ಕಾಲೇಜುಗಳು:** ತಮ್ಮದೇ ಆದ ಆಧುನಿಕ ಪಠ್ಯಕ್ರಮ ಮತ್ತು ಪರೀಕ್ಷಾ ವ್ಯವಸ್ಥೆಯನ್ನು ಹೊಂದಿದ್ದು, VTU ಪದವಿಯನ್ನು ನೀಡುತ್ತವೆ.\n"
                "- **ಖಾಸಗಿ / ರಾಜ್ಯ ವಿಶ್ವವಿದ್ಯಾಲಯಗಳು:** ಸ್ವತಂತ್ರ ಪಠ್ಯಕ್ರಮ ಮತ್ತು ಪದವಿ ನೀಡುವ ಅಧಿಕಾರ ಹೊಂದಿದ್ದು, KEA ಮೂಲಕ KCET ಕೋಟಾ ಸೀಟುಗಳನ್ನು ನೀಡುತ್ತವೆ."
            ),
            "suggestions_en": ["What is the cutoff for E001 UVCE?", "Which colleges have the lowest tuition fee?", "Explain KCET counselling choices"],
            "suggestions_kn": ["E001 UVCE ಕಟ್-ಆಫ್ ಎಷ್ಟು?", "ಕಡಿಮೆ ಶುಲ್ಕದ ಕಾಲೇಜುಗಳು ಯಾವುವು?", "KCET ಕೌನ್ಸೆಲಿಂಗ್ ಬಗ್ಗೆ ತಿಳಿಸಿ"],
        },
        {
            "id": "scholarship",
            "keywords": ["scholarship", "scholarships", "ssp", "nsp", "vidyasiri", "fee waiver", "financial aid", "loan"],
            "en": (
                "### Engineering Scholarships in Karnataka\n\n"
                "Students admitted through KCET can check eligibility for state & central scholarships:\n\n"
                "- **SSP (State Scholarship Portal — Karnataka):** Post-matric scholarships for SC, ST, OBC (Cat-1, 2A, 3A, 3B), and Minority students.\n"
                "- **Vidyasiri:** Food and accommodation assistance for eligible backward-class students staying outside hostels.\n"
                "- **NSP (National Scholarship Portal):** Central schemes such as AICTE Pragati (for girl students) and Saksham.\n"
                "- **KEA SNQ Quota:** Direct tuition fee reduction during KCET seat allotment for eligible low-income families.\n\n"
                "*Tip: Always verify current annual deadlines and income thresholds on `ssp.postmatric.karnataka.gov.in`.*"
            ),
            "kn": (
                "### ಕರ್ನಾಟಕದ ಎಂಜಿನಿಯರಿಂಗ್ ವಿದ್ಯಾರ್ಥಿವೇತನಗಳು\n\n"
                "- **SSP (ರಾಜ್ಯ ವಿದ್ಯಾರ್ಥಿವೇತನ ಪೋರ್ಟಲ್):** SC, ST, OBC (ಪ್ರವರ್ಗ-1, 2A, 3A, 3B) ಮತ್ತು ಅಲ್ಪಸಂಖ್ಯಾತ ವಿದ್ಯಾರ್ಥಿಗಳಿಗೆ ವಿದ್ಯಾರ್ಥಿವೇತನ.\n"
                "- **ವಿದ್ಯಾಸಿರಿ (Vidyasiri):** ವಸತಿ ನಿಲಯದಲ್ಲಿಲ್ಲದ ಅರ್ಹ ವಿದ್ಯಾರ್ಥಿಗಳಿಗೆ ಆಹಾರ ಮತ್ತು ವಸತಿ ಸಹಾಯಧನ.\n"
                "- **NSP (ರಾಷ್ಟ್ರೀಯ ಪೋರ್ಟಲ್):** AICTE ಪ್ರಗತಿ (ವಿದ್ಯಾರ್ಥಿನಿಯರಿಗೆ) ಮತ್ತು ಸಕ್ಷಮ್ ಯೋಜನೆಗಳು.\n"
                "- **KEA SNQ ಕೋಟಾ:** ಕಡಿಮೆ ಆದಾಯದ ಅರ್ಹ ಕುಟುಂಬಗಳಿಗೆ KCET ಹಂಚಿಕೆಯಲ್ಲೇ ಬೋಧನಾ ಶುಲ್ಕ ರಿಯಾಯಿತಿ."
            ),
            "suggestions_en": ["Which colleges have the lowest tuition fee?", "Explain KCET counselling choices", "Tell me about hostel and living costs"],
            "suggestions_kn": ["ಕಡಿಮೆ ಶುಲ್ಕದ ಕಾಲೇಜುಗಳು ಯಾವುವು?", "KCET ಕೌನ್ಸೆಲಿಂಗ್ ಬಗ್ಗೆ ತಿಳಿಸಿ", "ಹಾಸ್ಟೆಲ್ ಮತ್ತು ವಸತಿ ವೆಚ್ಚಗಳ ಬಗ್ಗೆ ತಿಳಿಸಿ"],
        },
    ]

    @classmethod
    def _get_session_ctx(cls, user_id: Optional[int], conversation_id: str) -> Dict[str, Any]:
        key = f"{user_id or 'anon'}:{conversation_id or 'default'}"
        if key not in cls._SESSION_CONTEXT:
            cls._SESSION_CONTEXT[key] = {
                "last_college_code": None,
                "last_topic": None,
                "last_category": None,
                "history": [],
            }
        return cls._SESSION_CONTEXT[key]

    @staticmethod
    def _record_turn(ctx: Dict[str, Any], user_msg: str, bot_msg: str, college_code: Optional[str] = None, topic: Optional[str] = None):
        if college_code:
            ctx["last_college_code"] = college_code
        if topic:
            ctx["last_topic"] = topic
        history = ctx.setdefault("history", [])
        history.append({"role": "user", "content": user_msg})
        history.append({"role": "assistant", "content": bot_msg[:800]})
        if len(history) > 12:
            ctx["history"] = history[-12:]

    @classmethod
    def _clean_typos(cls, text: str) -> str:
        out = text or ""
        for pat, repl in cls.TYPO_REPLACEMENTS:
            out = re.sub(pat, repl, out, flags=re.IGNORECASE)
        return out

    @classmethod
    def _normalize_name(cls, text: str) -> str:
        cleaned = cls._clean_typos(text)
        clean = re.sub(r"[^a-z0-9\s]", " ", cleaned.lower())
        clean = re.sub(r"\s+", " ", clean).strip()
        clean = re.sub(
            r"\b([a-z])\s+([a-z])(?:\s+([a-z]))?(?:\s+([a-z]))?\b",
            lambda m: "".join(g for g in m.groups() if g),
            clean,
        )
        return clean

    @classmethod
    def _distinctive_tokens(cls, name: str) -> List[str]:
        norm = cls._normalize_name(name)
        tokens = []
        for tok in norm.split():
            if tok in cls.COLLEGE_STOPWORDS:
                continue
            if len(tok) >= 3 or tok in {"rv", "ms", "ks", "mv", "sj", "bn", "at", "kp", "hk", "sk", "dr", "pes", "bms", "cmr", "nie", "sit", "bit"}:
                tokens.append(tok)
        return tokens

    @classmethod
    def _resolve_college(cls, db: Session, text: str) -> Optional[College]:
        cleaned = cls._clean_typos(text)
        lower = cleaned.lower()
        norm_text = cls._normalize_name(cleaned)

        code_match = re.search(r"\b(E\d{3})\b", cleaned, re.IGNORECASE)
        if code_match:
            col = db.query(College).filter_by(college_code=code_match.group(1).upper()).first()
            if col:
                return col

        for acr, code in cls.ACRONYM_TO_CODE.items():
            if re.search(rf"\b{re.escape(acr)}\b", norm_text):
                col = db.query(College).filter_by(college_code=code).first()
                if col:
                    return col

        if re.search(r"\bBIT\b", cleaned) or (
            re.search(r"\bbit\b", norm_text) and any(k in lower for k in ["bangalore", "bengaluru", "college", "cutoff", "fee", "location", "rank"])
        ):
            col = db.query(College).filter_by(college_code="E008").first()
            if col:
                return col

        if re.search(r"\bSIT\b", cleaned) or (
            re.search(r"\bsit\b", norm_text) and any(k in lower for k in ["tumkur", "tumakuru", "siddaganga", "college", "cutoff", "fee", "location", "rank"])
        ):
            col = db.query(College).filter_by(college_code="E016").first()
            if col:
                return col

        if re.search(r"\bpes\b", norm_text):
            code = "E141" if ("electronic city" in lower or "ec" in norm_text.split()) else "E009"
            col = db.query(College).filter_by(college_code=code).first()
            if col:
                return col

        if re.search(r"\bbms\b", norm_text):
            col = db.query(College).filter_by(college_code="E003").first()
            if col:
                return col

        if re.search(r"\brv\b", norm_text):
            col = db.query(College).filter_by(college_code="E005").first()
            if col:
                return col

        query_tokens = set(cls._distinctive_tokens(cleaned))
        question_noise = {
            "what", "where", "which", "who", "how", "when", "why", "tell", "about",
            "give", "show", "find", "list", "check", "know", "want", "get", "need",
            "please", "plz", "pls", "suggest", "recommend", "recommended",
            "cutoff", "cutoffs", "closing", "rank", "ranks", "fee", "fees",
            "tuition", "cost", "branch", "branches", "course", "courses",
            "seat", "seats", "intake", "location", "address", "situated",
            "located", "place", "detail", "details", "info", "information",
            "category", "quota", "hostel", "mess", "placement", "placements",
            "management", "snq", "comedk", "govt", "private", "mandatory",
            "nirf", "website", "compare", "comparison", "near", "nearby",
            "around", "lowest", "highest", "cheapest", "affordable", "budget",
            "kcet", "kea", "ugcet", "cet", "admission", "admissions", "city", "area"
        }
        query_tokens -= question_noise
        if not query_tokens:
            return None

        best_college = None
        best_score = 0.0
        for col in db.query(College).order_by(College.college_code.asc()).all():
            c_tokens = cls._distinctive_tokens(col.official_name)
            if not c_tokens:
                continue
            matched = [t for t in c_tokens if t in query_tokens]
            if not matched:
                continue
            coverage = len(matched) / len(c_tokens)
            strong_single = len(matched) == 1 and len(matched[0]) >= 5 and coverage >= 0.45
            if len(matched) < 2 and not strong_single:
                continue
            score = len(matched) * 10.0 + coverage * 5.0
            if score > best_score:
                best_score = score
                best_college = col

        return best_college

    @classmethod
    def _extract_category(cls, db: Session, text: str) -> Optional[str]:
        all_codes = {c.category_code.upper() for c in db.query(Category).all()}
        for code in sorted(all_codes, key=len, reverse=True):
            if re.search(rf"\b{re.escape(code)}\b", text, re.IGNORECASE):
                return code
        for broad in ["2A", "2B", "3A", "3B", "SC", "ST", "CAT-1", "CAT 1"]:
            if re.search(rf"\b{re.escape(broad)}\b", text, re.IGNORECASE):
                return broad
        return None

    @classmethod
    def _extract_branch_filter(cls, text: str) -> Optional[str]:
        lower = text.lower()
        for keywords, pattern in cls.BRANCH_PATTERNS:
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", lower):
                    return pattern
        return None

    @classmethod
    def _extract_district(cls, db: Session, text: str) -> Optional[str]:
        lower = cls._clean_typos(text).lower()
        for alias, canonical in sorted(cls.DISTRICT_ALIASES.items(), key=lambda x: -len(x[0])):
            if re.search(rf"\b{re.escape(alias)}\b", lower):
                return canonical
        db_districts = [d[0] for d in db.query(College.district).distinct().all() if d[0]]
        for d in db_districts:
            if re.search(rf"\b{re.escape(d.lower())}\b", lower):
                return d
        return None

    @classmethod
    def _district_filter_clause(cls, district_canonical: str):
        variants = cls.DISTRICT_SEARCH_VARIANTS.get(district_canonical, [district_canonical])
        clauses = []
        for v in variants:
            clauses.append(College.district.ilike(f"%{v}%"))
            # Match city/district in address after a comma/space so street names like "Mysore Road" in Bengaluru don't false-match Mysuru
            clauses.append(College.address.ilike(f"%, {v}%"))
            clauses.append(College.address.ilike(f"%,{v}%"))
        return or_(*clauses)

    @staticmethod
    def _extract_budget_cap(lower: str) -> Optional[int]:
        """Extract inline INR budget limit e.g. 'under 120000', 'below 1.5 lakh', 'budget 100k'."""
        lakh_m = re.search(
            r"(?:under|below|within|budget|max|upto|less than|<=)\s*₹?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l)\b",
            lower,
        )
        if lakh_m:
            return int(float(lakh_m.group(1)) * 100000)
        k_m = re.search(
            r"(?:under|below|within|budget|max|upto|less than|<=)\s*₹?\s*(\d{2,3})\s*k\b",
            lower,
        )
        if k_m:
            return int(k_m.group(1)) * 1000
        num_m = re.search(
            r"(?:under|below|within|budget|max|upto|less than|<=)\s*₹?\s*([\d,]{4,9})",
            lower,
        )
        if num_m:
            val = int(num_m.group(1).replace(",", ""))
            if val >= 10000:
                return val
        return None

    @classmethod
    def _resolve_multiple_colleges(cls, db: Session, text: str) -> List[College]:
        """Resolve 2+ colleges referenced in a comparison prompt (codes, acronyms, or names)."""
        cleaned = cls._clean_typos(text)
        norm_text = cls._normalize_name(cleaned)
        found: List[College] = []
        seen_codes = set()

        for m in re.finditer(r"\b(E\d{3})\b", cleaned, re.IGNORECASE):
            code = m.group(1).upper()
            if code not in seen_codes:
                col = db.query(College).filter_by(college_code=code).first()
                if col:
                    found.append(col)
                    seen_codes.add(code)

        acronym_map = dict(cls.ACRONYM_TO_CODE)
        acronym_map.update({"rv": "E005", "bms": "E003", "pes": "E009", "bit": "E008", "sit": "E016"})
        for acr, code in acronym_map.items():
            if code not in seen_codes and re.search(rf"\b{re.escape(acr)}\b", norm_text):
                col = db.query(College).filter_by(college_code=code).first()
                if col:
                    found.append(col)
                    seen_codes.add(code)

        return found[:5]

    @classmethod
    def _answer_college_comparison(cls, db: Session, colleges: List[College], language: str = "en") -> ChatResponse:
        is_kn = language == "kn"
        rows_md = []
        for col in colleges:
            fees = db.query(CollegeFee).filter_by(college_id=col.id).all()
            govt_fee = min((int(f.tuition_fee) for f in fees if f.tuition_fee and f.tuition_fee > 0), default=None)
            snq_fee = min((int(f.snq_fee) for f in fees if f.snq_fee and 0 < f.snq_fee <= 50000), default=None)
            priv_cands = [int(f.private_fee) for f in fees if f.private_fee and f.private_fee > 0] + [
                int(f.snq_fee) for f in fees if f.snq_fee and f.snq_fee > 50000
            ]
            priv_fee = min(priv_cands) if priv_cands else None
            best_gm = (
                db.query(func.min(KcetCutoff.closing_rank))
                .filter(KcetCutoff.college_id == col.id, KcetCutoff.category_code == "GM", KcetCutoff.closing_rank > 0)
                .scalar()
            )
            cb_rows = db.query(CollegeBranch).filter_by(college_id=col.id).all()
            intake = sum(int(cb.total_intake or 0) for cb in cb_rows)
            snq_seats = sum(int(cb.snq_seats or 0) for cb in cb_rows)
            dist = RecommendationEngine._resolve_effective_district(col.district, col.address, col.official_name)
            rows_md.append(
                f"| `{col.college_code}` | **{col.official_name}** | {dist} | "
                f"{f'₹{govt_fee:,}' if govt_fee else '-'} | "
                f"{f'₹{snq_fee:,}' if snq_fee else '-'} | "
                f"{f'₹{priv_fee:,}' if priv_fee else '-'} | "
                f"{f'{int(best_gm):,}' if best_gm else '-'} | "
                f"{f'{col.placement_rate:.1f}%' if col.placement_rate is not None else '-'} | "
                f"{f'₹{col.median_salary:.2f} LPA' if col.median_salary is not None else '-'} | "
                f"{intake} (SNQ {snq_seats}) |"
            )

        if is_kn:
            header = (
                "### ದೃಢೀಕೃತ ಕಾಲೇಜು ಹೋಲಿಕೆ (Grow With Gyan ಡೇಟಾಬೇಸ್):\n\n"
                "| ಕೋಡ್ | ಕಾಲೇಜು | ಜಿಲ್ಲೆ | ಸರ್ಕಾರಿ ಶುಲ್ಕ | SNQ ಶುಲ್ಕ | ಖಾಸಗಿ ಶುಲ್ಕ | ಉತ್ತಮ GM ಕಟ್-ಆಫ್ | ಉದ್ಯೋಗ % | ಮಧ್ಯಮ ವೇತನ | ಸೀಟುಗಳು |\n"
                "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
            )
        else:
            header = (
                "### Verified College Comparison (Grow With Gyan Database):\n\n"
                "| Code | College | District | Govt Tuition | SNQ Waiver | Private / COMEDK | Best GM Cutoff (2026 R1) | Placement % | Median Salary | Intake (SNQ) |\n"
                "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
            )

        return ChatResponse(
            reply=header + "\n".join(rows_md),
            intent="college_comparison",
            source_mode="database",
            grounded_data={"compared_codes": [c.college_code for c in colleges]},
            suggested_questions=[
                f"What is the cutoff for {colleges[0].college_code}?",
                f"What are the fees for {colleges[1].college_code}?",
                "What is the difference between CSE and ECE?",
            ] if not is_kn else cls._default_suggestions(language)[:3],
        )

    @classmethod
    def _answer_dataset_overview(cls, db: Session, language: str = "en") -> ChatResponse:
        is_kn = language == "kn"
        total_colleges = db.query(College).count()
        total_cutoffs = db.query(KcetCutoff).count()
        cutoff_colleges = db.query(func.count(func.distinct(KcetCutoff.college_id))).scalar() or 0
        total_categories = db.query(Category).count()
        total_branches = db.query(Branch).count()
        cb_stats = db.query(
            func.sum(CollegeBranch.total_intake),
            func.sum(CollegeBranch.comedk_seats),
            func.sum(CollegeBranch.mgmt_seats),
            func.sum(CollegeBranch.snq_seats),
        ).first()
        intake = int(cb_stats[0] or 0)
        comedk = int(cb_stats[1] or 0)
        mgmt = int(cb_stats[2] or 0)
        snq = int(cb_stats[3] or 0)

        if is_kn:
            reply = (
                "### Grow With Gyan ದೃಢೀಕೃತ ಡೇಟಾಬೇಸ್ ವಿವರಗಳು:\n\n"
                f"- **ಒಟ್ಟು ಎಂಜಿನಿಯರಿಂಗ್ ಕಾಲೇಜುಗಳು:** {total_colleges:,} (ಕರ್ನಾಟಕದ ಎಲ್ಲಾ ಜಿಲ್ಲೆಗಳು)\n"
                f"- **KCET 2026 ಸುತ್ತು 1 ಕಟ್-ಆಫ್ ದಾಖಲೆಗಳು:** {total_cutoffs:,} ({cutoff_colleges} ಕಾಲೇಜುಗಳು, {total_categories} ಅಧಿಕೃತ ಮೀಸಲಾತಿ ವರ್ಗಗಳು)\n"
                f"- **ವಿಭಾಗಗಳು ಮತ್ತು ಸೀಟುಗಳು:** {total_branches} ವಿಭಾಗಗಳು • ಒಟ್ಟು ಪ್ರವೇಶ ಸಾಮರ್ಥ್ಯ {intake:,} (COMEDK: {comedk:,}, ಮ್ಯಾನೇಜ್‌ಮೆಂಟ್: {mgmt:,}, SNQ: {snq:,})\n"
                "- **ಪ್ರಮುಖ ಸೂಚನೆ:** ಪ್ರಸ್ತುತ ಡೇಟಾಬೇಸ್ **KEA 2026 ಸುತ್ತು 1** KCET ಕಟ್-ಆಫ್‌ಗಳನ್ನು ಮಾತ್ರ ಹೊಂದಿದೆ (Round 2 ಅಥವಾ COMEDK/JEE ಕಟ್-ಆಫ್‌ಗಳಿಲ್ಲ)."
            )
        else:
            reply = (
                "### Grow With Gyan Verified Dataset Overview:\n\n"
                f"- **Engineering Colleges Indexed:** {total_colleges:,} across Karnataka\n"
                f"- **KCET Cutoff Records:** {total_cutoffs:,} **2026 Round 1** rows across {cutoff_colleges} colleges and {total_categories} official KEA reservation categories\n"
                f"- **Branches & Seat Matrix:** {total_branches} normalized branches • {intake:,} total intake seats (COMEDK: {comedk:,}, Management: {mgmt:,}, SNQ Waiver: {snq:,})\n"
                "- **Scope Note:** Cutoffs currently reflect **KEA UGCET 2026 Round 1** allotment data only (Round 2 and COMEDK/JEE closing ranks are not stored, so those are never guessed)."
            )
        return ChatResponse(
            reply=reply,
            intent="dataset_overview",
            source_mode="database",
            grounded_data={
                "colleges": total_colleges,
                "cutoffs": total_cutoffs,
                "categories": total_categories,
                "snq_seats": snq,
            },
            suggested_questions=cls._default_suggestions(language)[:3],
        )

    @classmethod
    def _answer_quota_colleges_query(cls, db: Session, text: str, lower: str, language: str = "en") -> Optional[ChatResponse]:
        is_kn = language == "kn"
        want_snq = "snq" in lower or "waiver" in lower or "supernumerary" in lower
        want_comedk = "comedk" in lower
        want_mgmt = "management" in lower or "mgmt" in lower
        if not (want_snq or want_comedk or want_mgmt):
            return None

        branch_filter = cls._extract_branch_filter(text)
        dist_filter = cls._extract_district(db, text)

        q = (
            db.query(CollegeBranch, College, Branch)
            .join(College, CollegeBranch.college_id == College.id)
            .join(Branch, CollegeBranch.branch_id == Branch.id)
        )
        if want_snq:
            q = q.filter(CollegeBranch.snq_seats > 0)
        elif want_comedk:
            q = q.filter(CollegeBranch.comedk_seats > 0)
        elif want_mgmt:
            q = q.filter(CollegeBranch.mgmt_seats > 0)

        if branch_filter:
            q = q.filter(
                or_(
                    Branch.normalized_branch_name.ilike(f"%{branch_filter}%"),
                    Branch.official_branch_name.ilike(f"%{branch_filter}%"),
                )
            )

        rows = q.limit(300).all()
        picked = []
        seen_c = set()
        for cb, col, br in rows:
            eff_dist = RecommendationEngine._resolve_effective_district(col.district, col.address, col.official_name)
            if dist_filter and not RecommendationEngine._district_matches(dist_filter, eff_dist):
                continue
            if col.id in seen_c:
                continue
            fee = db.query(CollegeFee).filter_by(college_id=col.id, branch_id=br.id).first() or db.query(CollegeFee).filter_by(college_id=col.id).first()
            if want_snq:
                fee_val = int(fee.snq_fee) if fee and fee.snq_fee and 0 < fee.snq_fee <= 50000 else None
                seats_val = int(cb.snq_seats or 0)
            elif want_comedk:
                fee_val = int(fee.private_fee) if fee and fee.private_fee and fee.private_fee > 0 else None
                seats_val = int(cb.comedk_seats or 0)
            else:
                fee_val = int(fee.private_fee) if fee and fee.private_fee and fee.private_fee > 0 else None
                seats_val = int(cb.mgmt_seats or 0)
            picked.append((col, br, eff_dist, seats_val, fee_val))
            seen_c.add(col.id)

        picked.sort(key=lambda x: (x[4] if x[4] is not None else 9999999, -x[3], x[0].college_code))
        top_picked = picked[:6]
        if not top_picked:
            return None

        quota_label = "SNQ" if want_snq else ("COMEDK" if want_comedk else "Management")
        if is_kn:
            lines = [
                f"- **{col.official_name}** (`{col.college_code}`, {dist}) — {br.normalized_branch_name}: **{seats} {quota_label} ಸೀಟುಗಳು**"
                + (f" • ಶುಲ್ಕ: ₹{fv:,}/ವರ್ಷ" if fv else "")
                for col, br, dist, seats, fv in top_picked
            ]
            reply = f"ಡೇಟಾಬೇಸ್‌ನಲ್ಲಿ ದೃಢೀಕೃತ **{quota_label}** ಕೋಟಾ ಸೀಟುಗಳಿರುವ ಪ್ರಮುಖ ಕಾಲೇಜುಗಳು ({len(picked)} ಹೊಂದಾಣಿಕೆಗಳು):\n\n" + "\n".join(lines)
        else:
            lines = [
                f"- **{col.official_name}** (`{col.college_code}`, {dist}) — {br.normalized_branch_name}: **{seats} {quota_label} seats**"
                + (f" • Fee: ₹{fv:,}/yr" if fv else "")
                for col, br, dist, seats, fv in top_picked
            ]
            reply = (
                f"Top verified colleges with **{quota_label}** seats in Grow With Gyan ({len(picked)} institutions matched):\n\n"
                + "\n".join(lines)
                + "\n\n*Tip: Use the **Recommender** page and pick `" + quota_label + "` under Quota Type to filter by max fee too.*"
            )
        return ChatResponse(
            reply=reply,
            intent="quota_colleges_lookup",
            source_mode="database",
            grounded_data={"quota": quota_label, "matched_colleges": len(picked)},
            suggested_questions=cls._default_suggestions(language)[:3],
        )

    @classmethod
    def _answer_best_colleges(
        cls,
        db: Session,
        text: str,
        student_profile: Optional[StudentProfile],
        language: str = "en"
    ) -> ChatResponse:
        is_kn = language == "kn"
        dist_filter = cls._extract_district(db, text)
        branch_filter = cls._extract_branch_filter(text)
        requested_cat = cls._extract_category(db, text)
        cat_code = requested_cat or (student_profile.category_code if student_profile and student_profile.category_code else "GM")
        matching_cats = get_matching_categories(cat_code)

        q = (
            db.query(
                College.college_code,
                College.official_name,
                College.district,
                College.address,
                College.college_type,
                func.min(KcetCutoff.closing_rank).label("best_rank")
            )
            .join(KcetCutoff, KcetCutoff.college_id == College.id)
            .join(Branch, KcetCutoff.branch_id == Branch.id)
            .filter(KcetCutoff.category_code.in_(matching_cats), KcetCutoff.closing_rank > 0)
        )
        if dist_filter:
            q = q.filter(cls._district_filter_clause(dist_filter))
        if branch_filter:
            q = q.filter(
                or_(
                    Branch.normalized_branch_name.ilike(f"%{branch_filter}%"),
                    Branch.official_branch_name.ilike(f"%{branch_filter}%")
                )
            )

        rows = (
            q.group_by(College.id)
            .order_by(func.min(KcetCutoff.closing_rank).asc(), College.college_code.asc())
            .limit(12)
            .all()
        )

        # Deduplicate colleges while excluding cross-city anomalies via effective district check
        picked = []
        seen_names = set()
        for r in rows:
            eff_dist = RecommendationEngine._resolve_effective_district(r.district, r.address, r.official_name)
            if dist_filter and not RecommendationEngine._district_matches(dist_filter, eff_dist):
                continue
            norm_short = re.sub(r"\(.*?\)", "", r.official_name).strip().lower()[:22]
            if norm_short in seen_names:
                continue
            seen_names.add(norm_short)
            min_fee = db.query(func.min(CollegeFee.tuition_fee)).join(
                College, College.id == CollegeFee.college_id
            ).filter(College.college_code == r.college_code, CollegeFee.tuition_fee > 0).scalar()
            picked.append((r, min_fee))
            if len(picked) >= 6:
                break

        scope_txt = dist_filter or ("ಕರ್ನಾಟಕ" if is_kn else "Karnataka")
        branch_txt = f" ({branch_filter})" if branch_filter else ""

        if picked:
            if is_kn:
                lines = [
                    f"{idx+1}. **{r.official_name}** (`{r.college_code}`) — `{cat_code}` ಕನಿಷ್ಠ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ: **{int(r.best_rank):,}**"
                    + (f" • ಸರ್ಕಾರಿ ಶುಲ್ಕ: ₹{int(mf):,}/ವರ್ಷ" if mf else "")
                    for idx, (r, mf) in enumerate(picked)
                ]
                reply = (
                    f"KEA ಸುತ್ತು 1 (2026) ಕಟ್-ಆಫ್ ಬೇಡಿಕೆಯ (ಅತ್ಯಂತ ಕಡಿಮೆ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ) ಪ್ರಕಾರ **{scope_txt}**{branch_txt} ನಲ್ಲಿರುವ ಪ್ರಮುಖ ಎಂಜಿನಿಯರಿಂಗ್ ಕಾಲೇಜುಗಳು:\n\n"
                    + "\n".join(lines)
                    + "\n\n*(ನಿಮ್ಮ ನಿಖರ ಶ್ರೇಣಿ ಮತ್ತು ಬಜೆಟ್‌ಗೆ ತಕ್ಕ ಆಯ್ಕೆಗಳಿಗಾಗಿ **ಕಾಲೇಜು ಭವಿಷ್ಯ** ಪುಟವನ್ನು ಬಳಸಿ.)*"
                )
            else:
                lines = [
                    f"{idx+1}. **{r.official_name}** (`{r.college_code}`) — `{cat_code}` Best Closing Rank: **{int(r.best_rank):,}**"
                    + (f" • Govt Tuition: ₹{int(mf):,}/yr" if mf else "")
                    for idx, (r, mf) in enumerate(picked)
                ]
                reply = (
                    f"Top engineering colleges in **{scope_txt}**{branch_txt} ranked by highest admission selectivity (lowest verified KEA Round 1, 2026 `{cat_code}` closing rank):\n\n"
                    + "\n".join(lines)
                    + "\n\n*Tip: Want matches tailored to your exact KCET rank and budget? Tell me your rank (e.g. `rank 15000`) or use the **Predict Colleges** page!*"
                )
        else:
            reply = (
                f"**{scope_txt}**{branch_txt} ಗೆ ಹೊಂದಾಣಿಕೆಯಾಗುವ ಕಟ್-ಆಫ್ ದಾಖಲೆಗಳು ಲಭ್ಯವಿಲ್ಲ."
                if is_kn else
                f"No cutoff records matched **{scope_txt}**{branch_txt} in the current dataset."
            )

        return ChatResponse(
            reply=reply,
            intent="best_colleges_lookup",
            source_mode="database",
            grounded_data={"district": dist_filter, "branch": branch_filter, "category": cat_code, "count": len(picked)},
            suggested_questions=[
                f"What is the cutoff for {picked[0][0].college_code}?",
                "What colleges can I get for rank 15000 in GM?",
                "Which colleges have the lowest tuition fee?"
            ] if (picked and not is_kn) else cls._default_suggestions(language)[:3],
        )

    @staticmethod
    def _format_location(college: College) -> str:
        eff_dist = RecommendationEngine._resolve_effective_district(college.district, college.address, college.official_name)
        if college.address and college.address.strip():
            return f"{college.address.strip()} ({eff_dist})"
        return f"{eff_dist}, Karnataka"

    @staticmethod
    def _default_suggestions(language: str) -> List[str]:
        if language == "kn":
            return [
                "E001 UVCE ಕಟ್-ಆಫ್ ಶ್ರೇಣಿ ಎಷ್ಟು?",
                "ಯಾವ ಕಾಲೇಜುಗಳಲ್ಲಿ ಕಡಿಮೆ ಬೋಧನಾ ಶುಲ್ಕವಿದೆ?",
                "Python ಮತ್ತು DSA ಕಲಿಯಲು ಹೇಗೆ ಪ್ರಾರಂಭಿಸುವುದು?",
                "CSE ಮತ್ತು ECE ನಡುವಿನ ವ್ಯತ್ಯಾಸವೇನು?"
            ]
        return [
            "What is the cutoff for E001 UVCE?",
            "Which colleges have the lowest tuition fee?",
            "How do I start learning Python & DSA?",
            "What is the difference between CSE and ECE?"
        ]

    @classmethod
    def _call_external_llm(
        cls,
        message: str,
        db_context: str,
        history: List[Dict[str, str]],
        language: str
    ) -> Optional[str]:
        """
        Optional live LLM invocation (Gemini or OpenAI) when an API key is configured.
        Always grounds college facts in db_context while answering general questions freely.
        """
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        openai_key = os.getenv("OPENAI_API_KEY")
        if not gemini_key and not openai_key:
            return None

        lang_instr = "Respond in natural, clear Kannada (ಕನ್ನಡ)." if language == "kn" else "Respond in clear, friendly English."
        system_prompt = (
            "You are Gyan Assistant, a Smart Hybrid AI Assistant on the Grow With Gyan KCET Engineering platform. "
            f"{lang_instr} "
            "Rules: "
            "1) If database facts are provided below, use those exact college names, codes, cutoffs, fees, and locations—never fabricate college-specific numbers. "
            "2) For general questions (greetings, programming, technology, career advice, study tips, science, definitions, or general knowledge), answer helpfully using your general knowledge. "
            "3) Keep formatting clean with headings and bullet points when useful, and stay concise for simple questions."
        )
        if db_context:
            system_prompt += f"\n\nVerified Grow With Gyan Database Context:\n{db_context}"

        try:
            if gemini_key:
                contents = []
                for turn in history[-6:]:
                    role = "user" if turn["role"] == "user" else "model"
                    contents.append({"role": role, "parts": [{"text": turn["content"]}]})
                contents.append({"role": "user", "parts": [{"text": message}]})

                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}"
                payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                }
                resp = httpx.post(url, json=payload, timeout=8.0)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if text:
                        return text

            if openai_key:
                msgs = [{"role": "system", "content": system_prompt}]
                msgs.extend(history[-6:])
                msgs.append({"role": "user", "content": message})
                resp = httpx.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "messages": msgs},
                    timeout=8.0,
                )
                if resp.status_code == 200:
                    text = resp.json()["choices"][0]["message"]["content"].strip()
                    if text:
                        return text
        except Exception:
            return None
        return None

    @classmethod
    def _match_general_kb(cls, lower: str, language: str) -> Optional[Tuple[str, str, List[str]]]:
        is_kn = language == "kn"
        for entry in cls.GENERAL_KB:
            for kw in entry["keywords"]:
                if re.search(rf"\b{re.escape(kw)}\b", lower) if kw.isascii() else (kw in lower):
                    reply = entry["kn"] if is_kn else entry["en"]
                    sugg = entry["suggestions_kn"] if is_kn else entry["suggestions_en"]
                    return entry["id"], reply, sugg
        return None

    @classmethod
    def _handle_greeting_or_casual(cls, text: str, lower: str, language: str) -> Optional[ChatResponse]:
        is_kn = language == "kn"

        if re.search(r"\b(hi|hello|hey|hii|helo|good morning|good afternoon|good evening|namaste|namaskara)\b", lower) or any(
            w in lower for w in ["ನಮಸ್ಕಾರ", "ಹಾಯ್", "ಹಲೋ", "ಶುಭೋದಯ"]
        ):
            reply = (
                "ನಮಸ್ಕಾರ! ನಾನು **ಜ್ಞಾನ ಸಹಾಯಕ (Gyan Assistant)** — ನಿಮ್ಮ ಸ್ಮಾರ್ಟ್ ಹೈಬ್ರಿಡ್ AI ಮಾರ್ಗದರ್ಶಕ. 😊\n\n"
                "ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ? ನೀವು ನನ್ನನ್ನು:\n"
                "- **KCET ಕಾಲೇಜುಗಳು, ಕಟ್-ಆಫ್‌ಗಳು ಮತ್ತು ಶುಲ್ಕಗಳು** (ಉದಾ: *E001 ಕಟ್-ಆಫ್ ಎಷ್ಟು?*)\n"
                "- **ಶ್ರೇಣಿ ಆಧಾರಿತ ಕಾಲೇಜು ಆಯ್ಕೆಗಳು** (ಉದಾ: *15000 ಶ್ರೇಣಿಗೆ ಕಾಲೇಜುಗಳು*)\n"
                "- **ಪ್ರೋಗ್ರಾಮಿಂಗ್, ಕೋಡಿಂಗ್, DSA ಮತ್ತು ವೃತ್ತಿ ಮಾರ್ಗದರ್ಶನ**\n"
                "- **ಸಾಮಾನ್ಯ ಜ್ಞಾನ ಮತ್ತು ಅಧ್ಯಯನ ಸಲಹೆಗಳು** — ಏನನ್ನಾದರೂ ಕೇಳಬಹುದು!"
                if is_kn else
                "Hello! 👋 I'm **Gyan Assistant**, your Smart Hybrid AI guide.\n\n"
                "How can I help you today? Feel free to ask me about:\n"
                "- **KCET Colleges, Cutoffs & Fees** (e.g., *Cutoff for RVCE* or *Where is E001?*)\n"
                "- **Rank & Category Guidance** (e.g., *Colleges for rank 15000 in GM*)\n"
                "- **Programming, Tech & Career Advice** (e.g., *How to learn Python & DSA?*)\n"
                "- **Study Tips, Engineering Branches & General Questions**"
            )
            return ChatResponse(
                reply=reply,
                intent="greeting",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        if any(w in lower for w in ["how are you", "how r u", "whats up", "what's up", "ಹೇಗಿದ್ದೀರಿ"]):
            reply = (
                "ನಾನು ಚೆನ್ನಾಗಿದ್ದೇನೆ, ಕೇಳಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು! 😊 ನಿಮ್ಮ KCET ಕಾಲೇಜು ಹುಡುಕಾಟ, ಕೋಡಿಂಗ್ ಪ್ರಶ್ನೆಗಳು ಅಥವಾ ವೃತ್ತಿ ಮಾರ್ಗದರ್ಶನಕ್ಕೆ ಸಹಾಯ ಮಾಡಲು ನಾನು ಸಿದ್ಧನಿದ್ದೇನೆ. ಇಂದು ನಿಮಗೆ ಯಾವ ವಿಷಯದಲ್ಲಿ ಸಹಾಯ ಬೇಕು?"
                if is_kn else
                "I'm doing great, thanks for asking! 😊 I'm ready to help with your KCET college search, coding questions, career planning, or anything else on your mind. What would you like to explore today?"
            )
            return ChatResponse(
                reply=reply,
                intent="casual_conversation",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        if any(w in lower for w in ["who are you", "what can you do", "your capabilities", "help me", "ನೀವು ಯಾರು", "ಏನು ಮಾಡಬಲ್ಲಿರಿ"]):
            reply = (
                "ನಾನು **ಜ್ಞಾನ ಸಹಾಯಕ**, **Grow With Gyan** ನ ಸ್ಮಾರ್ಟ್ ಹೈಬ್ರಿಡ್ AI ಸಹಾಯಕ:\n\n"
                "1. **ದೃಢೀಕೃತ KEA ಡೇಟಾಬೇಸ್ ಜ್ಞಾನ:** 242 ಕರ್ನಾಟಕ ಎಂಜಿನಿಯರಿಂಗ್ ಕಾಲೇಜುಗಳು, 20,664 Round 1 (2026) ಕಟ್-ಆಫ್‌ಗಳು, ಶುಲ್ಕ ರಚನೆ ಮತ್ತು ಸ್ಥಳಗಳ ನಿಖರ ಮಾಹಿತಿ.\n"
                "2. **ಸಾಮಾನ್ಯ AI ಜ್ಞಾನ:** ಪ್ರೋಗ್ರಾಮಿಂಗ್ (Python, Java, C++, Web Dev, DSA), ವೃತ್ತಿ ಮಾರ್ಗದರ್ಶನ, KEA ಕೌನ್ಸೆಲಿಂಗ್ ನಿಯಮಗಳು ಮತ್ತು ಸಾಮಾನ್ಯ ಪ್ರಶ್ನೆಗಳಿಗೆ ಉತ್ತರ."
                if is_kn else
                "I'm **Gyan Assistant**, a **Smart Hybrid AI** combining two sources:\n\n"
                "1. **Grow With Gyan Database:** Verified data for 242 Karnataka engineering colleges, 20,664 Round 1 (2026) KCET cutoffs, fees, seat matrices, and locations.\n"
                "2. **General AI Knowledge:** Coding & programming help, engineering branch comparisons, career & placement roadmaps, KEA counselling guidance, study tips, and everyday questions."
            )
            return ChatResponse(
                reply=reply,
                intent="assistant_info",
                source_mode="hybrid",
                suggested_questions=cls._default_suggestions(language),
            )

        if re.search(r"\b(thanks|thank you|thx|ty|dhanyavada|ok thanks)\b", lower) or "ಧನ್ಯವಾದ" in lower:
            reply = (
                "ತುಂಬಾ ಸ್ವಾಗತ! 😊 ನಿಮಗೆ ಇನ್ನೂ ಯಾವುದೇ ಪ್ರಶ್ನೆಗಳಿದ್ದರೆ ಧಾರಾಳವಾಗಿ ಕೇಳಿ."
                if is_kn else
                "You're very welcome! 😊 Let me know anytime if you have more questions about colleges, cutoffs, coding, or career planning."
            )
            return ChatResponse(
                reply=reply,
                intent="casual_thanks",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        if re.search(r"\b(bye|goodbye|see you)\b", lower):
            reply = (
                "ಶುಭವಾಗಲಿ! ನಿಮ್ಮ KCET ಪ್ರವೇಶ ಮತ್ತು ಎಂಜಿನಿಯರಿಂಗ್ ಪಯಣಕ್ಕೆ ಶುಭ ಹಾರೈಕೆಗಳು. 👋"
                if is_kn else
                "Goodbye and best of luck with your KCET admissions and engineering journey! 👋 Come back anytime."
            )
            return ChatResponse(
                reply=reply,
                intent="casual_bye",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        return None

    @classmethod
    def _build_college_facts_text(cls, db: Session, college: College) -> str:
        loc_str = cls._format_location(college)
        fees = db.query(CollegeFee).filter_by(college_id=college.id).all()
        tuition_vals = sorted({int(f.tuition_fee) for f in fees if f.tuition_fee and f.tuition_fee > 0})
        snq_vals = sorted({int(f.snq_fee) for f in fees if f.snq_fee and 0 < f.snq_fee <= 50000})
        priv_vals = sorted(
            {int(f.private_fee) for f in fees if f.private_fee and f.private_fee > 0}
            | {int(f.snq_fee) for f in fees if f.snq_fee and f.snq_fee > 50000}
        )
        cb_rows = db.query(CollegeBranch).filter_by(college_id=college.id).all()
        total_intake = sum(int(cb.total_intake or 0) for cb in cb_rows)
        snq_seats = sum(int(cb.snq_seats or 0) for cb in cb_rows)
        comedk_seats = sum(int(cb.comedk_seats or 0) for cb in cb_rows)
        mgmt_seats = sum(int(cb.mgmt_seats or 0) for cb in cb_rows)
        cutoffs = (
            db.query(KcetCutoff, Branch)
            .join(Branch, KcetCutoff.branch_id == Branch.id)
            .filter(KcetCutoff.college_id == college.id, KcetCutoff.category_code == "GM")
            .order_by(KcetCutoff.closing_rank.asc())
            .limit(5)
            .all()
        )
        cut_summary = ", ".join(f"{b.branch_code}: {int(c.closing_rank):,}" for c, b in cutoffs) or "None for GM"
        fee_parts = []
        if tuition_vals:
            fee_parts.append(f"Govt Tuition: ₹{tuition_vals[0]:,}/yr")
        if snq_vals:
            fee_parts.append(f"SNQ Fee: ₹{snq_vals[0]:,}/yr")
        if priv_vals:
            fee_parts.append(
                f"Private/Mgmt Fee: ₹{priv_vals[0]:,}" + (f"–₹{priv_vals[-1]:,}" if priv_vals[-1] != priv_vals[0] else "") + "/yr"
            )
        extra_parts = []
        if college.nirf_rank:
            extra_parts.append(f"NIRF Rank: #{college.nirf_rank}")
        if college.placement_rate is not None:
            extra_parts.append(f"UG Placement Rate (NIRF): {college.placement_rate:.1f}%")
        if college.median_salary is not None:
            extra_parts.append(f"Median Salary (NIRF): ₹{college.median_salary:.2f} LPA")
        if college.official_website:
            extra_parts.append(f"Website: {college.official_website}")
        return (
            f"College: {college.official_name} ({college.college_code}), "
            f"Location: {loc_str}, Type: {college.college_type}, "
            + (", ".join(fee_parts) if fee_parts else "Fee: Refer KEA")
            + (f", {', '.join(extra_parts)}" if extra_parts else "")
            + f", Seats across branches: Total Intake={total_intake}, COMEDK={comedk_seats}, Mgmt={mgmt_seats}, SNQ={snq_seats}"
            + f", Sample GM Cutoffs (2026 R1): {cut_summary}"
        )

    @classmethod
    def _answer_college_query(
        cls,
        db: Session,
        college: College,
        text: str,
        lower: str,
        student_profile: Optional[StudentProfile],
        language: str = "en",
        ctx: Optional[Dict[str, Any]] = None
    ) -> ChatResponse:
        loc_str = cls._format_location(college)
        is_kn = language == "kn"

        asks_location = any(w in lower for w in ["location", "address", "where", "located", "situated", "place", "ಸ್ಥಳ", "ವಿಳಾಸ", "ಎಲ್ಲಿದೆ"])
        asks_cutoff = any(w in lower for w in ["cutoff", "cut-off", "closing rank", "rank", "ಕಟ್-ಆಫ್", "ಶ್ರೇಣಿ"])
        asks_fee = any(w in lower for w in ["fee", "fees", "tuition", "cost", "snq", "private", "comedk", "management", "mgmt", "ಶುಲ್ಕ", "ವೆಚ್ಚ"])
        asks_branches = any(w in lower for w in ["branch", "branches", "course", "courses", "seat", "seats", "intake", "ವಿಭಾಗ", "ಸೀಟು"])
        asks_career_or_general = any(w in lower for w in ["scope", "career", "good", "review", "advice", "compare", "vs", "how to prepare"])

        # Verified NIRF Placements, Median Salary, NIRF Rank, and Official Website handler
        if any(w in lower for w in ["placement", "package", "salary", "ctc", "median", "nirf", "website", "url", "hostel fee", "ಪ್ಲೇಸ್‌ಮೆಂಟ್", "ಪ್ಯಾಕೇಜ್", "ವೇತನ", "ಉದ್ಯೋಗ", "ವೆಬ್‌ಸೈಟ್"]):
            min_fee = db.query(func.min(CollegeFee.tuition_fee)).filter(
                CollegeFee.college_id == college.id, CollegeFee.tuition_fee > 0
            ).scalar()
            fee_txt = f"₹{int(min_fee):,}/year" if min_fee else ("ದಾಖಲಾಗಿಲ್ಲ" if is_kn else "Not listed")
            has_nirf_stats = (
                college.nirf_rank is not None
                or college.placement_rate is not None
                or college.median_salary is not None
            )
            website_str = college.official_website if college.official_website else ("ದಾಖಲಾಗಿಲ್ಲ" if is_kn else "Not listed")
            if is_kn:
                lines = [
                    f"**{college.official_name}** (`{college.college_code}`) ಕುರಿತು ದೃಢೀಕೃತ ಮಾಹಿತಿ:\n",
                    f"- **ಸ್ಥಳ:** {loc_str}",
                    f"- **ಪ್ರಕಾರ:** {college.college_type} ({college.affiliation})",
                    f"- **ಸರ್ಕಾರಿ ಕೋಟಾ ಬೋಧನಾ ಶುಲ್ಕ:** {fee_txt}",
                    f"- **ಅಧಿಕೃತ ವೆಬ್‌ಸೈಟ್:** {website_str}",
                ]
                if college.nirf_rank is not None:
                    lines.append(f"- **NIRF ಶ್ರೇಯಾಂಕ (2025):** #{college.nirf_rank}")
                if college.placement_rate is not None:
                    lines.append(f"- **ದೃಢೀಕೃತ UG ಉದ್ಯೋಗ ಪ್ರಮಾಣ (NIRF):** **{college.placement_rate:.1f}%**")
                if college.median_salary is not None:
                    lines.append(f"- **ಮಧ್ಯಮ ವಾರ್ಷಿಕ ವೇತನ (NIRF):** **₹{college.median_salary:.2f} LPA**")
                if not has_nirf_stats:
                    lines.append("\n**ಪ್ಲೇಸ್‌ಮೆಂಟ್ / NIRF ವಿವರ:** ಈ ಕಾಲೇಜು ಕೋಡ್‌ಗೆ ಪ್ರಸ್ತುತ ಡೇಟಾಬೇಸ್‌ನಲ್ಲಿ ಅಧಿಕೃತ NIRF ಪ್ಲೇಸ್‌ಮೆಂಟ್ ಸಂಖ್ಯೆಗಳು ಲಭ್ಯವಿಲ್ಲ (ಹೀಗಾಗಿ ಅಂದಾಜು ಸಂಖ್ಯೆಗಳನ್ನು ನೀಡಲಾಗಿಲ್ಲ). ಅಧಿಕೃತ ವೆಬ್‌ಸೈಟ್ ಅಥವಾ `nirfindia.org` ಪರಿಶೀಲಿಸಿ.")
                reply = "\n".join(lines)
            else:
                lines = [
                    f"Verified Grow With Gyan data for **{college.official_name}** (`{college.college_code}`):\n",
                    f"- **Location:** {loc_str}",
                    f"- **Type:** {college.college_type} ({college.affiliation})",
                    f"- **Verified Govt Quota Tuition:** {fee_txt}",
                    f"- **Official Website:** {website_str}",
                ]
                if college.nirf_rank is not None:
                    lines.append(f"- **NIRF Rank (2025 Engineering):** **#{college.nirf_rank}**")
                if college.placement_rate is not None:
                    lines.append(f"- **UG Placement Rate (Official NIRF):** **{college.placement_rate:.1f}%**")
                if college.median_salary is not None:
                    lines.append(f"- **Median Salary (Official NIRF):** **₹{college.median_salary:.2f} LPA**")
                if not has_nirf_stats:
                    lines.append(
                        "\n**About Placements / NIRF:** Official NIRF UG placement stats aren't recorded for this specific KEA institution code yet (so I won't guess unverified figures). "
                        "Check the official website above or `nirfindia.org` for institution filings."
                    )
                reply = "\n".join(lines)

            asks_website_only = (
                any(w in lower for w in ["website", "url", "ವೆಬ್‌ಸೈಟ್"])
                and not any(w in lower for w in ["placement", "package", "salary", "ctc", "median", "nirf", "ಪ್ಲೇಸ್‌ಮೆಂಟ್", "ಪ್ಯಾಕೇಜ್", "ವೇತನ", "ಉದ್ಯೋಗ"])
            )
            return ChatResponse(
                reply=reply,
                intent="college_placement_lookup" if (has_nirf_stats or (asks_website_only and bool(college.official_website))) else "hybrid_college_advice",
                source_mode="database" if (has_nirf_stats or (asks_website_only and bool(college.official_website))) else "hybrid",
                grounded_data={
                    "college_code": college.college_code,
                    "nirf_rank": college.nirf_rank,
                    "placement_rate": college.placement_rate,
                    "median_salary": college.median_salary,
                    "official_website": college.official_website,
                },
                suggested_questions=[
                    f"What is the cutoff for {college.college_code}?",
                    f"What branches are offered in {college.college_code}?",
                    "Which colleges have the highest median salary?"
                ] if not is_kn else cls._default_suggestions(language)[:3]
            )

        if asks_location and not (asks_cutoff or asks_fee or asks_branches):
            reply = (
                (
                    f"**{college.official_name}** (`{college.college_code}`)\n\n"
                    f"- **ಸ್ಥಳ:** {college.address if college.address else f'{college.district}, ಕರ್ನಾಟಕ'}\n"
                    f"- **ಜಿಲ್ಲೆ:** {college.district}\n"
                    f"- **ಕಾಲೇಜು ಪ್ರಕಾರ:** {college.college_type}\n"
                    f"- **ಸಂಯೋಜನೆ:** {college.affiliation}"
                ) if is_kn else (
                    f"**{college.official_name}** (`{college.college_code}`)\n\n"
                    f"- **Location:** {college.address if college.address else f'{college.district}, Karnataka'}\n"
                    f"- **District:** {college.district}\n"
                    f"- **College Type:** {college.college_type}\n"
                    f"- **Affiliation:** {college.affiliation}"
                )
            )
            return ChatResponse(
                reply=reply,
                intent="college_location_lookup",
                source_mode="database",
                grounded_data={"college_code": college.college_code, "address": college.address, "district": college.district},
                suggested_questions=[
                    f"What is the cutoff for {college.college_code}?",
                    f"What are the fees for {college.college_code}?",
                    f"What branches are offered in {college.college_code}?"
                ] if not is_kn else cls._default_suggestions(language)[:3]
            )

        if asks_fee and not (asks_cutoff or asks_branches):
            fees = db.query(CollegeFee).filter_by(college_id=college.id).all()
            cb_rows = db.query(CollegeBranch).filter_by(college_id=college.id).all()
            total_intake = sum(int(cb.total_intake or 0) for cb in cb_rows)
            comedk_seats = sum(int(cb.comedk_seats or 0) for cb in cb_rows)
            mgmt_seats = sum(int(cb.mgmt_seats or 0) for cb in cb_rows)
            snq_seats = sum(int(cb.snq_seats or 0) for cb in cb_rows)
            govt_seats = sum(
                int(cb.govt_seats) if cb.govt_seats and cb.govt_seats > 0
                else max(0, int(cb.total_intake or 0) - int(cb.comedk_seats or 0) - int(cb.mgmt_seats or 0))
                for cb in cb_rows
            )
            if fees:
                tuition_vals = sorted({int(f.tuition_fee) for f in fees if f.tuition_fee and f.tuition_fee > 0})
                # Genuine SNQ waiver tuition is <= 50,000; higher imported values represent Management quota range
                snq_vals = sorted({int(f.snq_fee) for f in fees if f.snq_fee and 0 < f.snq_fee <= 50000})
                comedk_vals = sorted({int(f.private_fee) for f in fees if f.private_fee and f.private_fee > 0})
                mgmt_vals = sorted({int(f.snq_fee) for f in fees if f.snq_fee and f.snq_fee > 50000})
                tuition_str = (
                    f"₹{tuition_vals[0]:,}" if len(tuition_vals) == 1
                    else f"₹{tuition_vals[0]:,} – ₹{tuition_vals[-1]:,}"
                ) if tuition_vals else ("ದಾಖಲಾಗಿಲ್ಲ" if is_kn else "Not recorded")

                if is_kn:
                    lines = [
                        f"**{college.official_name}** (`{college.college_code}`) ದೃಢೀಕೃತ ಶುಲ್ಕ ಮತ್ತು ಸೀಟು ವಿವರಗಳು:\n",
                        f"- **ಸರ್ಕಾರಿ ಕೋಟಾ ಬೋಧನಾ ಶುಲ್ಕ:** {tuition_str}/ವರ್ಷ",
                        f"- **ಪ್ರಮಾಣಿತ ಕಡ್ಡಾಯ ವಾರ್ಷಿಕ ಶುಲ್ಕ:** ₹{int(fees[0].mandatory_annual_fees):,}/ವರ್ಷ",
                    ]
                    if snq_vals:
                        snq_str = f"₹{snq_vals[0]:,}" if len(snq_vals) == 1 else f"₹{snq_vals[0]:,} – ₹{snq_vals[-1]:,}"
                        lines.append(f"- **SNQ ಕೋಟಾ ಬೋಧನಾ ಶುಲ್ಕ:** {snq_str}/ವರ್ಷ")
                    if comedk_vals:
                        c_str = f"₹{comedk_vals[0]:,}" if len(comedk_vals) == 1 else f"₹{comedk_vals[0]:,} – ₹{comedk_vals[-1]:,}"
                        lines.append(f"- **COMEDK / ಖಾಸಗಿ ಶುಲ್ಕ:** {c_str}/ವರ್ಷ")
                    if mgmt_vals:
                        m_str = f"₹{mgmt_vals[0]:,}" if len(mgmt_vals) == 1 else f"₹{mgmt_vals[0]:,} – ₹{mgmt_vals[-1]:,}"
                        lines.append(f"- **ಮ್ಯಾನೇಜ್‌ಮೆಂಟ್ ಕೋಟಾ ಶುಲ್ಕ ಶ್ರೇಣಿ:** {m_str}/ವರ್ಷ")
                    if total_intake > 0:
                        lines.append(
                            f"- **ಸೀಟು ಹಂಚಿಕೆ (ಒಟ್ಟು {total_intake}):** ಸರ್ಕಾರಿ {govt_seats} • COMEDK {comedk_seats} • ಮ್ಯಾನೇಜ್‌ಮೆಂಟ್ {mgmt_seats} • SNQ {snq_seats}"
                        )
                    lines.append(f"- **ಸ್ಥಳ:** {loc_str}")
                    reply = "\n".join(lines)
                else:
                    lines = [
                        f"Verified fee & seat matrix records for **{college.official_name}** (`{college.college_code}`):\n",
                        f"- **Government Quota Tuition:** {tuition_str}/year",
                        f"- **Standard Mandatory Annual Fees:** ₹{int(fees[0].mandatory_annual_fees):,}/year",
                    ]
                    if snq_vals:
                        snq_str = f"₹{snq_vals[0]:,}" if len(snq_vals) == 1 else f"₹{snq_vals[0]:,} – ₹{snq_vals[-1]:,}"
                        lines.append(f"- **SNQ Quota Tuition Waiver:** {snq_str}/year")
                    if comedk_vals:
                        c_str = f"₹{comedk_vals[0]:,}" if len(comedk_vals) == 1 else f"₹{comedk_vals[0]:,} – ₹{comedk_vals[-1]:,}"
                        lines.append(f"- **COMEDK / Private Tuition:** {c_str}/year")
                    if mgmt_vals:
                        m_str = f"₹{mgmt_vals[0]:,}" if len(mgmt_vals) == 1 else f"₹{mgmt_vals[0]:,} – ₹{mgmt_vals[-1]:,}"
                        lines.append(f"- **Management Quota Tuition Range:** {m_str}/year")
                    if total_intake > 0:
                        lines.append(
                            f"- **Verified Seat Matrix (Total Intake {total_intake}):** Govt {govt_seats} • COMEDK {comedk_seats} • Management {mgmt_seats} • SNQ {snq_seats}"
                        )
                    lines.append(f"- **Location:** {loc_str}")
                    reply = "\n".join(lines)
            else:
                reply = (
                    f"**{college.official_name}** (`{college.college_code}`) ಗಾಗಿ ಪ್ರತ್ಯೇಕ ಶುಲ್ಕ ಸಾಲುಗಳು ದಾಖಲಾಗಿಲ್ಲ; ಅಧಿಕೃತ KEA ಶುಲ್ಕ ಆದೇಶವನ್ನು ಪರಿಶೀಲಿಸಿ."
                    if is_kn else
                    f"No separate fee rows are listed for **{college.official_name}** (`{college.college_code}`) in the fee table; please refer to the latest KEA fee order."
                )
            return ChatResponse(
                reply=reply,
                intent="college_fee_lookup",
                source_mode="database",
                grounded_data={"college_code": college.college_code},
                suggested_questions=[
                    f"What is the cutoff for {college.college_code}?",
                    f"Where is {college.college_code} located?",
                    f"What branches are offered in {college.college_code}?"
                ] if not is_kn else cls._default_suggestions(language)[:3]
            )

        if asks_branches and not asks_cutoff:
            cb_rows = (
                db.query(CollegeBranch, Branch)
                .join(Branch, CollegeBranch.branch_id == Branch.id)
                .filter(CollegeBranch.college_id == college.id)
                .order_by(Branch.branch_code.asc())
                .all()
            )
            if cb_rows:
                if is_kn:
                    branch_lines = [
                        f"- **{b.branch_code}** — {b.official_branch_name} (ಪ್ರವೇಶ ಸಾಮರ್ಥ್ಯ: {cb.total_intake or '-'}, KEA ಸರ್ಕಾರಿ ಸೀಟುಗಳು: {cb.govt_seats if cb.govt_seats is not None else '-'})"
                        for cb, b in cb_rows[:15]
                    ]
                    extra = f"\n*(ದಾಖಲಾದ {len(cb_rows)} ವಿಭಾಗಗಳಲ್ಲಿ 15 ಅನ್ನು ತೋರಿಸಲಾಗುತ್ತಿದೆ.)*" if len(cb_rows) > 15 else ""
                    reply = (
                        f"**{college.official_name}** (`{college.college_code}`) ವಿಭಾಗಗಳು ಮತ್ತು ಸೀಟು ಪಟ್ಟಿ:\n\n"
                        + "\n".join(branch_lines) + extra + f"\n\n**ಸ್ಥಳ:** {loc_str}"
                    )
                else:
                    branch_lines = [
                        f"- **{b.branch_code}** — {b.official_branch_name} (Intake: {cb.total_intake or '-'}, KEA Govt Seats: {cb.govt_seats if cb.govt_seats is not None else '-'})"
                        for cb, b in cb_rows[:15]
                    ]
                    extra = f"\n*(Showing 15 of {len(cb_rows)} recorded branches.)*" if len(cb_rows) > 15 else ""
                    reply = (
                        f"Recorded engineering branches and seat matrix for **{college.official_name}** (`{college.college_code}`):\n\n"
                        + "\n".join(branch_lines) + extra + f"\n\n**Location:** {loc_str}"
                    )
            else:
                cutoff_branches = (
                    db.query(Branch)
                    .join(KcetCutoff, KcetCutoff.branch_id == Branch.id)
                    .filter(KcetCutoff.college_id == college.id)
                    .distinct()
                    .all()
                )
                if cutoff_branches:
                    b_list = "\n".join(f"- **{b.branch_code}** — {b.official_branch_name}" for b in cutoff_branches[:15])
                    reply = (
                        f"**{college.official_name}** (`{college.college_code}`) KEA ಹಂಚಿಕೆ ಕಟ್-ಆಫ್‌ಗಳಿರುವ ವಿಭಾಗಗಳು:\n\n{b_list}"
                        if is_kn else
                        f"Branches with KEA allotment cutoffs for **{college.official_name}** (`{college.college_code}`):\n\n{b_list}"
                    )
                else:
                    reply = (
                        f"**{college.official_name}** (`{college.college_code}`) ವಿಭಾಗಗಳ ಪಟ್ಟಿ ಲಭ್ಯವಿಲ್ಲ."
                        if is_kn else
                        f"Branch seat-matrix details aren't listed for **{college.official_name}** (`{college.college_code}`)."
                    )
            return ChatResponse(
                reply=reply,
                intent="college_branches_lookup",
                source_mode="database",
                grounded_data={"college_code": college.college_code, "branch_count": len(cb_rows)},
                suggested_questions=[
                    f"What is the cutoff for {college.college_code}?",
                    f"What are the fees for {college.college_code}?"
                ] if not is_kn else cls._default_suggestions(language)[:3]
            )

        # Cutoffs / General College Overview (with optional mixed career/AI advice)
        requested_cat = cls._extract_category(db, text)
        active_cat = requested_cat or (ctx.get("last_category") if ctx else None) or (
            student_profile.category_code if student_profile and student_profile.category_code else "GM"
        )
        if ctx and requested_cat:
            ctx["last_category"] = requested_cat
        matching_cats = get_matching_categories(active_cat)
        branch_filter = cls._extract_branch_filter(text)

        cutoff_q = (
            db.query(KcetCutoff, Branch)
            .join(Branch, KcetCutoff.branch_id == Branch.id)
            .filter(KcetCutoff.college_id == college.id)
        )
        if branch_filter:
            cutoff_q = cutoff_q.filter(
                or_(
                    Branch.normalized_branch_name.ilike(f"%{branch_filter}%"),
                    Branch.official_branch_name.ilike(f"%{branch_filter}%")
                )
            )

        raw_cutoffs = (
            cutoff_q.filter(KcetCutoff.category_code.in_(matching_cats))
            .order_by(KcetCutoff.closing_rank.asc())
            .limit(24)
            .all()
        )
        cat_note = ""
        if not raw_cutoffs:
            raw_cutoffs = cutoff_q.order_by(KcetCutoff.closing_rank.asc()).limit(24).all()
            if raw_cutoffs and requested_cat:
                cat_note = (
                    f"*(ಈ ಕಾಲೇಜಿನಲ್ಲಿ `{requested_cat}` ವರ್ಗಕ್ಕೆ ಪ್ರತ್ಯೇಕ ಕಟ್-ಆಫ್ ದಾಖಲಾಗಿಲ್ಲ; ಲಭ್ಯವಿರುವ ಇತರ ವರ್ಗಗಳನ್ನು ತೋರಿಸಲಾಗುತ್ತಿದೆ.)*\n\n"
                    if is_kn else
                    f"*(No allotment rank was recorded specifically for `{requested_cat}` here; showing other available categories.)*\n\n"
                )

        filtered_cutoffs = []
        seen_cut_keys = set()
        for c, b in raw_cutoffs:
            ck = (b.normalized_branch_name.lower(), c.category_code)
            if ck in seen_cut_keys:
                continue
            seen_cut_keys.add(ck)
            filtered_cutoffs.append((c, b))
            if len(filtered_cutoffs) >= 8:
                break

        min_fee = db.query(func.min(CollegeFee.tuition_fee)).filter(
            CollegeFee.college_id == college.id, CollegeFee.tuition_fee > 0
        ).scalar()
        fee_line = (
            (f"₹{int(min_fee):,}/ವರ್ಷ (ಸರ್ಕಾರಿ ಕೋಟಾ ಬೋಧನಾ ಶುಲ್ಕ)" if min_fee else "ದಾಖಲಾಗಿಲ್ಲ")
            if is_kn else
            (f"₹{int(min_fee):,}/year (Govt Quota Tuition)" if min_fee else "Not recorded")
        )

        if filtered_cutoffs:
            if is_kn:
                cut_list = "\n".join([
                    f"- **{b.normalized_branch_name}** ({c.category_code}): ಮುಕ್ತಾಯ ಶ್ರೇಣಿ **{int(c.closing_rank):,}** ({c.counselling_round}, {c.exam_year})"
                    for c, b in filtered_cutoffs
                ])
                reply = (
                    f"**{college.official_name}** (`{college.college_code}`) ದೃಢೀಕೃತ ಐತಿಹಾಸಿಕ KCET ಕಟ್-ಆಫ್ ಮುಕ್ತಾಯ ಶ್ರೇಣಿಗಳು:\n\n"
                    f"{cat_note}{cut_list}\n\n"
                    f"**ಸ್ಥಳ:** {loc_str}\n"
                    f"**ಪ್ರಕಾರ:** {college.college_type} ({college.affiliation})\n"
                    f"**ದೃಢೀಕೃತ ಬೋಧನಾ ಶುಲ್ಕ:** {fee_line}"
                )
            else:
                cut_list = "\n".join([
                    f"- **{b.normalized_branch_name}** ({c.category_code}): Closing Rank **{int(c.closing_rank):,}** ({c.counselling_round}, {c.exam_year})"
                    for c, b in filtered_cutoffs
                ])
                reply = (
                    f"Here are verified historical KCET cutoff closing ranks for **{college.official_name}** (`{college.college_code}`):\n\n"
                    f"{cat_note}{cut_list}\n\n"
                    f"**Location:** {loc_str}\n"
                    f"**Type:** {college.college_type} ({college.affiliation})\n"
                    f"**Verified Tuition:** {fee_line}"
                )
        else:
            reply = (
                f"**{college.official_name}** (`{college.college_code}`)\n\n"
                f"- **ಸ್ಥಳ:** {loc_str}\n- **ಪ್ರಕಾರ:** {college.college_type} ({college.affiliation})\n- **ದೃಢೀಕೃತ ಬೋಧನಾ ಶುಲ್ಕ:** {fee_line}"
                if is_kn else
                f"**{college.official_name}** (`{college.college_code}`)\n\n"
                f"- **Location:** {loc_str}\n- **Type:** {college.college_type} ({college.affiliation})\n- **Verified Tuition:** {fee_line}"
            )

        mode = "database"
        if asks_career_or_general:
            mode = "hybrid"
            kb_hit = cls._match_general_kb(lower, language)
            if kb_hit:
                reply += "\n\n---\n" + kb_hit[1]
            else:
                reply += (
                    "\n\n**ಸಾಮಾನ್ಯ ಸಲಹೆ:** ಕಾಲೇಜು ಆಯ್ಕೆಮಾಡುವಾಗ ನಿಮ್ಮ ಬಜೆಟ್, ಪ್ರಯಾಣ ದೂರ, ಪಠ್ಯಕ್ರಮ (ಸ್ವಾಯತ್ತ vs VTU) ಮತ್ತು ನೀವು ಬಯಸುವ ವಿಭಾಗದ ಪಠ್ಯವನ್ನು ಪರಿಶೀಲಿಸಿ."
                    if is_kn else
                    "\n\n**General Guidance:** When evaluating this college, compare the branch curriculum, commute/hostel fit, and your long-term skill goals alongside historical cutoffs."
                )

        return ChatResponse(
            reply=reply,
            intent="college_cutoff_lookup",
            source_mode=mode,
            grounded_data={
                "college_code": college.college_code,
                "category_used": active_cat,
                "cutoffs_returned": len(filtered_cutoffs)
            },
            suggested_questions=[
                f"What are the fees for {college.college_code}?",
                f"Where is {college.college_code} located?",
                f"What branches are offered in {college.college_code}?"
            ] if not is_kn else cls._default_suggestions(language)[:3]
        )

    @classmethod
    def _general_ai_fallback(cls, text: str, lower: str, ctx: Dict[str, Any], language: str) -> ChatResponse:
        is_kn = language == "kn"

        # 1. Check simple math expression e.g. "25 * 48" or "what is 150 + 250"
        math_m = re.match(r"^(?:what is|calculate|eval)?\s*([\d\s\+\-\*\/\(\)\.]+)\??$", lower)
        if math_m and any(op in math_m.group(1) for op in ["+", "-", "*", "/"]):
            expr = math_m.group(1).strip()
            if re.fullmatch(r"[\d\s\+\-\*\/\(\)\.]+", expr):
                try:
                    val = eval(expr, {"__builtins__": {}}, {})  # safe arithmetic-only regex checked
                    reply = (
                        f"`{expr}` = **{val:,}**" if isinstance(val, (int, float)) else f"`{expr}` = **{val}**"
                    )
                    return ChatResponse(
                        reply=reply,
                        intent="general_math",
                        source_mode="general_ai",
                        suggested_questions=cls._default_suggestions(language),
                    )
                except Exception:
                    pass

        # 2. Check Groq AI + Pydantic structured output first (if GROQ_API_KEY is configured)
        groq_res = GroqStructuredService.generate_chat_response(
            message=text,
            db_context="",
            history=ctx.get("history", []),
            language=language,
        )
        if groq_res:
            return ChatResponse(
                reply=groq_res.reply,
                intent=groq_res.intent or "general_ai",
                source_mode="general_ai",
                suggested_questions=groq_res.suggested_questions or cls._default_suggestions(language),
            )

        # 3. Check optional fallback LLM (if GEMINI_API_KEY or OPENAI_API_KEY is configured)
        llm_reply = cls._call_external_llm(text, "", ctx.get("history", []), language)
        if llm_reply:
            return ChatResponse(
                reply=llm_reply,
                intent="general_ai",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        # 3. Check built-in General AI Knowledge Base
        kb_hit = cls._match_general_kb(lower, language)
        if kb_hit:
            topic_id, kb_reply, sugg = kb_hit
            ctx["last_topic"] = topic_id
            return ChatResponse(
                reply=kb_reply,
                intent=f"general_{topic_id}",
                source_mode="general_ai",
                suggested_questions=sugg,
            )

        # 4. Handle common open-ended topics gracefully (never refuse with "could not verify in DB"!)
        if any(w in lower for w in ["weather", "temperature", "forecast", "rain", "climate", "ಹವಾಮಾನ"]):
            reply = (
                "ನನ್ನಲ್ಲಿ ನೇರ ಹವಾಮಾನ ಸೆನ್ಸರ್‌ಗಳು ಅಥವಾ ಲೈವ್ ವೆದರ್ API ಸಂಪರ್ಕವಿಲ್ಲ, ಆದ್ದರಿಂದ ಪ್ರಸ್ತುತ ತಾಪಮಾನವನ್ನು ನೇರವಾಗಿ ತೋರಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ. ☀️\n\n"
                "ಆದರೆ ನೀವು Google Weather ಅಥವಾ `weather.com` ನಲ್ಲಿ ಕ್ಷಣದಲ್ಲೇ ಪರಿಶೀಲಿಸಬಹುದು. ಇದಲ್ಲದೆ KCET ಕಾಲೇಜುಗಳು, ಕೋಡಿಂಗ್ ಅಥವಾ ಅಧ್ಯಯನದ ಬಗ್ಗೆ ಕೇಳಲು ಬಯಸುವಿರಾ?"
                if is_kn else
                "I don't have a live weather feed connected right now to check real-time temperatures! ☀️\n\n"
                "You can check current conditions quickly on Google Weather or `weather.com`. Meanwhile, I'd be happy to help with KCET colleges, engineering branches, programming, or study advice!"
            )
            return ChatResponse(
                reply=reply,
                intent="general_weather_info",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        # Simple code / programming requests even if language name wasn't matched earlier
        if any(w in lower for w in ["program", "code", "loop", "function", "fibonacci", "factorial", "prime", "palindrome", "binary search", "java", "c++"]):
            if "java" in lower:
                reply = (
                    "### Java Programming Quick Start\n\n"
                    "**Java** is strongly typed, object-oriented, and widely used in enterprise backends and campus coding tests.\n\n"
                    "```java\n"
                    "public class Main {\n"
                    "    public static void main(String[] args) {\n"
                    "        System.out.println(\"Hello from Grow With Gyan!\");\n"
                    "    }\n"
                    "}\n"
                    "```"
                ) if not is_kn else (
                    "### Java ಪ್ರೋಗ್ರಾಮಿಂಗ್ ಪರಿಚಯ\n\n"
                    "```java\n"
                    "public class Main {\n"
                    "    public static void main(String[] args) {\n"
                    "        System.out.println(\"Hello from Grow With Gyan!\");\n"
                    "    }\n"
                    "}\n"
                    "```"
                )
            elif "c++" in lower or "cpp" in lower:
                reply = (
                    "### C++ Quick Start\n\n"
                    "**C++** is super fast and a favorite for competitive programming and DSA.\n\n"
                    "```cpp\n"
                    "#include <iostream>\n"
                    "using namespace std;\n"
                    "int main() {\n"
                    "    cout << \"Hello KCET Engineers!\" << endl;\n"
                    "    return 0;\n"
                    "}\n"
                    "```"
                )
            else:
                reply = (
                    "### Programming Help\n\n"
                    "Here is a clean Python template you can run right away:\n\n"
                    "```python\n"
                    "def solve(items):\n"
                    "    return [x for x in items]\n\n"
                    "print(solve([1, 2, 3]))\n"
                    "```\n\n"
                    "Tell me which language (Python, C++, Java, JavaScript) or specific problem you're working on and I'll walk through it step by step!"
                ) if not is_kn else (
                    "### ಪ್ರೋಗ್ರಾಮಿಂಗ್ ಸಹಾಯ\n\n"
                    "ನೀವು ಯಾವ ಭಾಷೆ (Python, C++, Java, JavaScript) ಅಥವಾ ನಿರ್ದಿಷ್ಟ ಕೋಡಿಂಗ್ ಸಮಸ್ಯೆಯ ಬಗ್ಗೆ ತಿಳಿಯಲು ಬಯಸುತ್ತೀರಿ ಎಂದು ಹೇಳಿ — ನಾನು ಹಂತ-ಹಂತವಾಗಿ ವಿವರಿಸುತ್ತೇನೆ!"
                )
            return ChatResponse(
                reply=reply,
                intent="general_programming",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(language),
            )

        # Follow-up expansion if user says "tell me more" / "explain simpler" / "example"
        if any(w in lower for w in ["more", "simpler", "simple", "example", "elaborate", "explain again", "ಇನ್ನಷ್ಟು", "ಉದಾಹರಣೆ"]) and ctx.get("last_topic"):
            for entry in cls.GENERAL_KB:
                if entry["id"] == ctx["last_topic"]:
                    return ChatResponse(
                        reply=(entry["kn"] if is_kn else entry["en"]),
                        intent=f"general_{entry['id']}",
                        source_mode="general_ai",
                        suggested_questions=(entry["suggestions_kn"] if is_kn else entry["suggestions_en"]),
                    )

        # Friendly conversational catch-all (no database failure refusal!)
        if is_kn:
            reply = (
                f"ನೀವು **\"{text}\"** ಕುರಿತು ಕೇಳಿರುವುದು ಒಳ್ಳೆಯ ಪ್ರಶ್ನೆ!\n\n"
                "ನಾನು ನಿಮಗೆ ಈ ಕೆಳಗಿನ ಕ್ಷೇತ್ರಗಳಲ್ಲಿ ವಿವರವಾದ ಸಹಾಯ ನೀಡಬಲ್ಲೆ:\n"
                "- **KCET ಕಾಲೇಜುಗಳು & ಕಟ್-ಆಫ್‌ಗಳು:** ಯಾವುದೇ ಕಾಲೇಜಿನ (ಉದಾ: `E001`, `RVCE`, `BMSCE`) ಕಟ್-ಆಫ್, ಶುಲ್ಕ, ವಿಳಾಸ ಅಥವಾ ನಿಮ್ಮ ಶ್ರೇಣಿಗೆ ತಕ್ಕ ಕಾಲೇಜುಗಳು.\n"
                "- **ಎಂಜಿನಿಯರಿಂಗ್ ಮತ್ತು ಕೌನ್ಸೆಲಿಂಗ್:** ವಿಭಾಗಗಳ ಹೋಲಿಕೆ (CSE vs ECE vs AIML), KEA ಆಯ್ಕೆಗಳು (Choice 1–4), SNQ ಮತ್ತು ವಿದ್ಯಾರ್ಥಿವೇತನಗಳು.\n"
                "- **ಕೋಡಿಂಗ್ ಮತ್ತು ವೃತ್ತಿ:** Python, Java, C++, DSA, ವೆಬ್ ಅಭಿವೃದ್ಧಿ, SQL, AI/ML ಮತ್ತು ಪ್ಲೇಸ್‌ಮೆಂಟ್ ತಯಾರಿ.\n\n"
                "ನಿಮಗೆ ಯಾವ ಅಂಶದ ಬಗ್ಗೆ ಹೆಚ್ಚು ವಿವರ ಬೇಕು ಎಂದು ತಿಳಿಸಿ!"
            )
        else:
            reply = (
                f"Great question about **\"{text}\"**!\n\n"
                "Here is how I can jump right in and help you with that—tell me a little more about what you're looking for, or pick one of these areas:\n"
                "- **College & KCET Data:** Specific college cutoffs, fees, locations, branch intakes, or rank-based matches across 242 Karnataka colleges.\n"
                "- **Engineering & Counselling Guidance:** Branch comparisons (CSE vs ISE vs ECE vs AIML), KEA counselling choices (Choice 1–4), SNQ quota, and scholarships.\n"
                "- **Tech, Coding & Careers:** Python, Java, C++, DSA, Web/APIs, SQL/DBMS, AI/ML concepts, resume tips, and placement prep."
            )
        return ChatResponse(
            reply=reply,
            intent="general_assistant",
            source_mode="general_ai",
            suggested_questions=cls._default_suggestions(language),
        )

    @classmethod
    def answer_query(
        cls,
        db: Session,
        message: str,
        user_id: Optional[int] = None,
        language: str = "en",
        conversation_id: str = "default"
    ) -> ChatResponse:
        text = message.strip()
        cleaned_text = cls._clean_typos(text)
        lower = cleaned_text.lower()
        lang = "kn" if language == "kn" else "en"
        is_kn = lang == "kn"
        ctx = cls._get_session_ctx(user_id, conversation_id)

        # Helper to finalize & save context before returning
        def finish(resp: ChatResponse, college_code: Optional[str] = None, topic: Optional[str] = None) -> ChatResponse:
            cls._record_turn(ctx, text, resp.reply, college_code=college_code, topic=topic)
            return resp

        # 1. Greetings & casual conversation
        greeting_resp = cls._handle_greeting_or_casual(text, lower, lang)
        if greeting_resp:
            return finish(greeting_resp)

        # 2. Fetch latest recommendation run & profile if logged in
        latest_run = None
        latest_items: List[RecommendationItem] = []
        student_profile = None
        if user_id:
            latest_run = db.query(RecommendationRun).filter_by(user_id=user_id).order_by(
                desc(RecommendationRun.created_at)
            ).first()
            if latest_run:
                latest_items = db.query(RecommendationItem).filter_by(
                    recommendation_run_id=latest_run.id
                ).all()
            student_profile = db.query(StudentProfile).filter_by(user_id=user_id).first()

        # 2b. Multi-college comparison in chat (e.g. "compare E001 and E003" or "RVCE vs BMSCE")
        if any(w in lower for w in ["compare", "vs", "versus", "comparison", "ಹೋಲಿಸಿ", "ಹೋಲಿಕೆ"]):
            multi_cols = cls._resolve_multiple_colleges(db, cleaned_text)
            if len(multi_cols) >= 2:
                return finish(cls._answer_college_comparison(db, multi_cols, language=lang))

        # 2c. Best / Top colleges query (check BEFORE single-college lookup so "best college in bengaluru" never mis-matches!)
        norm_for_best = cls._normalize_name(cleaned_text)
        has_explicit_acronym = any(
            re.search(rf"\b{re.escape(acr)}\b", norm_for_best)
            for acr in list(cls.ACRONYM_TO_CODE.keys()) + ["rv", "bms", "pes"]
        )
        asks_placement_leaderboard = (
            any(w in lower for w in ["placement", "placements", "salary", "median salary", "package", "nirf", "ವೇತನ", "ಪ್ಲೇಸ್‌ಮೆಂಟ್", "ಉದ್ಯೋಗ"])
            and any(w in lower for w in ["top", "best", "highest", "which", "list", "show", "report", "colleges", "ಅತಿ ಹೆಚ್ಚು", "ಉತ್ತಮ", "ಯಾವ"])
            and not any(w in lower for w in ["prepare", "preparation", "tips", "roadmap", "interview", "resume", "ಸಿದ್ಧತೆ"])
            and not re.search(r"\bE\d{3}\b", cleaned_text, re.IGNORECASE)
            and not has_explicit_acronym
        )
        if asks_placement_leaderboard:
            ranked_cols = (
                db.query(College)
                .filter(College.median_salary.isnot(None))
                .order_by(College.median_salary.desc(), College.college_code.asc())
                .all()
            )
            seen_inst, top_placed = set(), []
            for c in ranked_cols:
                short_key = re.sub(r"[^a-z]", "", c.official_name.lower())[:14]
                if short_key in seen_inst:
                    continue
                seen_inst.add(short_key)
                top_placed.append(c)
                if len(top_placed) >= 8:
                    break
            if top_placed:
                if is_kn:
                    lines = [
                        f"{i+1}. **{c.official_name}** (`{c.college_code}`) — ಮಧ್ಯಮ ವೇತನ: **₹{c.median_salary:.2f} LPA**"
                        + (f" • ಉದ್ಯೋಗ: **{c.placement_rate:.1f}%**" if c.placement_rate is not None else "")
                        + (f" • NIRF **#{c.nirf_rank}**" if c.nirf_rank else "")
                        for i, c in enumerate(top_placed)
                    ]
                    reply = "ಅಧಿಕೃತ **NIRF UG (4-ವರ್ಷದ)** ವರದಿಗಳ ಆಧಾರದ ಮೇಲೆ ಅತಿ ಹೆಚ್ಚು ಮಧ್ಯಮ ವೇತನ ಹೊಂದಿರುವ ಪ್ರಮುಖ KEA ಕಾಲೇಜುಗಳು:\n\n" + "\n".join(lines)
                else:
                    lines = [
                        f"{i+1}. **{c.official_name}** (`{c.college_code}`) — Median Salary: **₹{c.median_salary:.2f} LPA**"
                        + (f" • Placed: **{c.placement_rate:.1f}%**" if c.placement_rate is not None else "")
                        + (f" • NIRF **#{c.nirf_rank}**" if c.nirf_rank else "")
                        for i, c in enumerate(top_placed)
                    ]
                    reply = (
                        "Top KEA engineering colleges in Grow With Gyan ranked by verified **NIRF UG (4-Year) Median Salary**:\n\n"
                        + "\n".join(lines)
                        + "\n\n*Ask about any college by name or code (e.g., `RVCE placement` or `E006 fees`) for cutoffs, fees, and website links.*"
                    )
                return finish(ChatResponse(
                    reply=reply,
                    intent="placement_leaderboard_lookup",
                    source_mode="database",
                    grounded_data={"count": len(top_placed)},
                    suggested_questions=[
                        "What is the placement and median salary of RVCE?",
                        "Compare E005 and E006",
                        "What is the cutoff for E009 PES University?"
                    ] if not is_kn else cls._default_suggestions(lang)[:3],
                ))

        asks_best_colleges = (
            any(w in lower for w in ["best", "top", "good", "famous", "popular", "premier", "ಅತ್ಯುತ್ತಮ", "ಟಾಪ್"])
            and any(w in lower for w in ["college", "colleges", "institute", "institutes", "ಕಾಲೇಜು", "ಕಾಲೇಜುಗಳು"])
            and not re.search(r"\bE\d{3}\b", cleaned_text, re.IGNORECASE)
            and not has_explicit_acronym
        )
        if asks_best_colleges:
            return finish(cls._answer_best_colleges(db, cleaned_text, student_profile, language=lang))

        # 3. Recommendation explanation ("Why was X recommended?")
        if ("why" in lower and ("recommended" in lower or "selected" in lower or "suggest" in lower)) or (
            "ಏಕೆ" in lower and ("ಶಿಫಾರಸು" in lower or "ಆಯ್ಕೆ" in lower)
        ):
            if latest_items:
                matched_item = None
                resolved = cls._resolve_college(db, text)
                if resolved:
                    matched_item = next((it for it in latest_items if it.college_id == resolved.id), None)
                if not matched_item:
                    q_tokens = set(cls._distinctive_tokens(text))
                    for it in latest_items:
                        c_code = it.college.college_code.lower()
                        c_tokens = set(cls._distinctive_tokens(it.college.official_name))
                        if c_code in lower or (q_tokens & c_tokens):
                            matched_item = it
                            break

                if is_kn:
                    scope_label = (
                        "ಬೋಧನಾ ಶುಲ್ಕ + ಕಡ್ಡಾಯ ವಾರ್ಷಿಕ ಶುಲ್ಕ"
                        if latest_run.budget_scope == "tuition_only"
                        else "ಒಟ್ಟು ವಾರ್ಷಿಕ ವೆಚ್ಚ (ಬೋಧನೆ, ಕಡ್ಡಾಯ, ಹಾಸ್ಟೆಲ್, ಮೆಸ್ ಮತ್ತು ಇತರೆ)"
                    )
                    if matched_item:
                        loc = cls._format_location(matched_item.college)
                        reply = (
                            f"**{matched_item.college.official_name}** (`{matched_item.college.college_code}`) ಅನ್ನು "
                            f"**{matched_item.branch.normalized_branch_name}** ವಿಭಾಗಕ್ಕಾಗಿ ಶಿಫಾರಸು ಮಾಡಲಾಗಿದೆ ಏಕೆಂದರೆ:\n"
                            f"- **ಐತಿಹಾಸಿಕ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ:** {int(matched_item.historical_cutoff_rank):,} (`{latest_run.category_code}` ವರ್ಗದಲ್ಲಿ).\n"
                            f"- **ವಿದ್ಯಾರ್ಥಿ ಶ್ರೇಣಿ ಹೋಲಿಕೆ:** ನಿಮ್ಮ KCET ಶ್ರೇಣಿ {latest_run.kcet_rank:,} ಅರ್ಹವಾಗಿದೆ ({matched_item.eligibility_status}).\n"
                            f"- **ಬಜೆಟ್ ಹೊಂದಾಣಿಕೆ:** ಅಂದಾಜು {scope_label} ₹{int(matched_item.estimated_annual_cost):,} ಆಗಿದ್ದು, ನಿಮ್ಮ ₹{int(latest_run.annual_budget):,} ಬಜೆಟ್ ಮಿತಿಯೊಳಗಿದೆ.\n"
                            f"- **ಸ್ಥಳ:** {loc}."
                        )
                    else:
                        items_summary = "\n".join([
                            f"{idx+1}. **{it.college.official_name}** ({it.branch.normalized_branch_name}) — ಕಟ್-ಆಫ್: {int(it.historical_cutoff_rank):,}, ವೆಚ್ಚ: ₹{int(it.estimated_annual_cost):,}"
                            for idx, it in enumerate(latest_items[:5])
                        ])
                        reply = (
                            f"ನಿಮ್ಮ ಟಾಪ್ {len(latest_items)} ಶಿಫಾರಸುಗಳನ್ನು ನಿಮ್ಮ KCET ಶ್ರೇಣಿ ({latest_run.kcet_rank:,}), "
                            f"ವರ್ಗ (`{latest_run.category_code}`) ಮತ್ತು ವಾರ್ಷಿಕ ಬಜೆಟ್ (₹{int(latest_run.annual_budget):,}) ಆಧರಿಸಿ ಲೆಕ್ಕಹಾಕಲಾಗಿದೆ:\n\n{items_summary}"
                        )
                else:
                    scope_label = (
                        "tuition + mandatory annual fees"
                        if latest_run.budget_scope == "tuition_only"
                        else "total annual cost (tuition, mandatory, hostel, mess & other)"
                    )
                    if matched_item:
                        loc = cls._format_location(matched_item.college)
                        reply = (
                            f"**{matched_item.college.official_name}** (`{matched_item.college.college_code}`) "
                            f"was recommended for **{matched_item.branch.normalized_branch_name}** because:\n"
                            f"- **Historical Closing Rank:** {int(matched_item.historical_cutoff_rank):,} (under your `{latest_run.category_code}` search).\n"
                            f"- **Student Rank Comparison:** Your KCET rank of {latest_run.kcet_rank:,} qualified ({matched_item.eligibility_status}).\n"
                            f"- **Budget Alignment:** The estimated {scope_label} of ₹{int(matched_item.estimated_annual_cost):,} fits within your ₹{int(latest_run.annual_budget):,} budget.\n"
                            f"- **Location:** {loc}."
                        )
                    else:
                        items_summary = "\n".join([
                            f"{idx+1}. **{it.college.official_name}** ({it.branch.normalized_branch_name}) — Cutoff: {int(it.historical_cutoff_rank):,}, Est. Cost: ₹{int(it.estimated_annual_cost):,}"
                            for idx, it in enumerate(latest_items[:5])
                        ])
                        reply = (
                            f"Your top {len(latest_items)} recommendations were matched based on your "
                            f"KCET rank ({latest_run.kcet_rank:,}), category (`{latest_run.category_code}`), and budget (₹{int(latest_run.annual_budget):,}):\n\n{items_summary}"
                        )
            else:
                reply = (
                    "ನೀವು ಇನ್ನೂ ಕಾಲೇಜು ಭವಿಷ್ಯ ಲೆಕ್ಕಾಚಾರ ನಡೆಸಿಲ್ಲ, ಅಥವಾ ಲಾಗಿನ್ ಆಗಿಲ್ಲ. **ಕಾಲೇಜು ಭವಿಷ್ಯ** ಪುಟದಲ್ಲಿ ನಿಮ್ಮ ಶ್ರೇಣಿ ಮತ್ತು ಬಜೆಟ್ ನಮೂದಿಸಿದರೆ ಪ್ರತಿ ಶಿಫಾರಸಿನ ಕಾರಣವನ್ನು ವಿವರಿಸುತ್ತೇನೆ!"
                    if is_kn else
                    "You haven't run a personalized prediction yet (or you're not logged in). Head to **Predict Colleges**, enter your KCET rank, category, and budget, and I'll break down why each college was selected!"
                )
            return finish(ChatResponse(
                reply=reply,
                intent="why_recommended",
                source_mode="database",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 4. Specific College Lookup (direct OR follow-up pronoun referencing ctx["last_college_code"])
        is_plural_district_listing = (
            cls._extract_district(db, cleaned_text) is not None
            and bool(re.search(r"\b(colleges|list|show)\b", lower))
            and not re.search(r"\bE\d{3}\b", cleaned_text, re.IGNORECASE)
        )
        college_obj = None if is_plural_district_listing else cls._resolve_college(db, text)
        is_followup_college = False
        if not college_obj and ctx.get("last_college_code"):
            has_pronoun = bool(re.search(r"\b(it|its|this college|that college|there|same college)\b", lower)) or any(
                w in lower for w in ["ಅದರ", "ಅಲ್ಲಿ", "ಈ ಕಾಲೇಜು", "ಆ ಕಾಲೇಜು"]
            )
            is_global_aggregate = bool(re.search(r"\b(colleges|college types|which colleges|lowest|cheapest|highest|best|top|list|all)\b", lower))
            followup_attr = any(
                w in lower
                for w in [
                    "fee", "fees", "tuition", "management", "mgmt", "snq", "comedk", "private",
                    "govt", "mandatory", "hostel", "location", "address", "where", "branch",
                    "branches", "seat", "cutoff", "cut-off", "rank", "placement", "placements",
                    "package", "salary", "ctc", "median", "nirf", "website", "url",
                    "ಶುಲ್ಕ", "ಸ್ಥಳ", "ವಿಭಾಗ", "ಕಟ್-ಆಫ್", "ವೇತನ", "ಉದ್ಯೋಗ", "ಪ್ಲೇಸ್‌ಮೆಂಟ್"
                ]
            )
            # Also follow up if user just typed a category like "what about 2AG?" (not asking what a category means)
            is_cat_definition = any(w in lower for w in ["mean", "meaning", "explain", "what is", "what does", "definition", "ಎಂದರೇನು", "ಅರ್ಥ"])
            cat_only = bool(cls._extract_category(db, text)) and not is_cat_definition and len(text.split()) <= 5
            if has_pronoun or (followup_attr and not is_global_aggregate and len(text.split()) <= 8) or cat_only:
                college_obj = db.query(College).filter_by(college_code=ctx["last_college_code"]).first()
                is_followup_college = college_obj is not None

        if college_obj:
            # If Groq or an external LLM is configured and user asked a mixed/explanatory question, enrich via Pydantic-validated Groq + DB facts!
            if not is_followup_college and any(w in lower for w in ["explain", "advice", "should i", "review", "career", "placement", "placements", "worth", "scope"]):
                db_facts = cls._build_college_facts_text(db, college_obj)
                groq_res = GroqStructuredService.generate_chat_response(
                    message=text,
                    db_context=db_facts,
                    history=ctx.get("history", []),
                    language=lang,
                )
                if groq_res:
                    return finish(
                        ChatResponse(
                            reply=groq_res.reply,
                            intent=groq_res.intent or "hybrid_college_advice",
                            source_mode="hybrid",
                            grounded_data={"college_code": college_obj.college_code},
                            suggested_questions=groq_res.suggested_questions or cls._default_suggestions(lang)[:3],
                        ),
                        college_code=college_obj.college_code,
                    )
                llm_reply = cls._call_external_llm(text, db_facts, ctx.get("history", []), lang)
                if llm_reply:
                    return finish(
                        ChatResponse(
                            reply=llm_reply,
                            intent="hybrid_college_advice",
                            source_mode="hybrid",
                            grounded_data={"college_code": college_obj.college_code},
                            suggested_questions=cls._default_suggestions(lang)[:3],
                        ),
                        college_code=college_obj.college_code,
                    )
            resp = cls._answer_college_query(db, college_obj, text, lower, student_profile, language=lang, ctx=ctx)
            return finish(resp, college_code=college_obj.college_code)

        # 5. Rank-based eligibility lookup from DB (supports optional inline budget cap & effective district)
        rank_match = re.search(r"\b(?:rank\s*(?:is|of|:)?\s*(\d{1,6})|(\d{3,6})\s*rank)\b", lower)
        if not rank_match and "ಶ್ರೇಣಿ" in lower:
            kr_m = re.search(r"(\d{2,6})", lower)
            if kr_m:
                rank_match = kr_m
        if rank_match and not any(w in lower for w in ["closing rank", "meaning", "what does", "how do", "ಎಂದರೇನು", "ಅರ್ಥ"]):
            rank_val = int(rank_match.group(1) or (rank_match.group(2) if rank_match.lastindex and rank_match.lastindex >= 2 else 0))
            if rank_val > 0:
                cat_input = cls._extract_category(db, text) or (student_profile.category_code if student_profile else "GM")
                matching_cats = get_matching_categories(cat_input)
                branch_filter = cls._extract_branch_filter(text)
                dist_filter = cls._extract_district(db, text)
                budget_cap = cls._extract_budget_cap(lower)

                q = (
                    db.query(KcetCutoff, College, Branch)
                    .join(College, KcetCutoff.college_id == College.id)
                    .join(Branch, KcetCutoff.branch_id == Branch.id)
                    .filter(KcetCutoff.category_code.in_(matching_cats), KcetCutoff.closing_rank >= rank_val)
                )
                if branch_filter:
                    q = q.filter(or_(Branch.normalized_branch_name.ilike(f"%{branch_filter}%"), Branch.official_branch_name.ilike(f"%{branch_filter}%")))
                if dist_filter:
                    q = q.filter(cls._district_filter_clause(dist_filter))

                rows = q.order_by(KcetCutoff.closing_rank.asc()).limit(120).all()
                seen, top_rows = set(), []
                for cut, col, br in rows:
                    eff_dist = RecommendationEngine._resolve_effective_district(col.district, col.address, col.official_name)
                    if dist_filter and not RecommendationEngine._district_matches(dist_filter, eff_dist):
                        continue
                    if (col.id, br.id) in seen:
                        continue
                    min_fee = db.query(func.min(CollegeFee.tuition_fee)).filter(
                        CollegeFee.college_id == col.id, CollegeFee.tuition_fee > 0
                    ).scalar()
                    if budget_cap and min_fee and min_fee > budget_cap:
                        continue
                    seen.add((col.id, br.id))
                    top_rows.append((cut, col, br, min_fee, eff_dist))
                    if len(top_rows) >= 5:
                        break

                budget_txt = f" within ₹{budget_cap:,}" if budget_cap else ""
                if top_rows:
                    if is_kn:
                        lines = [
                            f"- **{col.official_name}** (`{col.college_code}`, {eff_dist}) — **{br.normalized_branch_name}**: ಮುಕ್ತಾಯ ಶ್ರೇಣಿ **{int(cut.closing_rank):,}** ({cut.category_code})"
                            + (f", ಶುಲ್ಕ: ₹{int(mf):,}/ವರ್ಷ" if mf else "")
                            for cut, col, br, mf, eff_dist in top_rows
                        ]
                        reply = f"ಶ್ರೇಣಿ **{rank_val:,}**{budget_txt} ಕ್ಕೆ ಅರ್ಹವಿರುವ ಸುತ್ತು 1 (2026) ಆಯ್ಕೆಗಳು (ವರ್ಗ `{cat_input}`):\n\n" + "\n".join(lines)
                    else:
                        lines = [
                            f"- **{col.official_name}** (`{col.college_code}`, {eff_dist}) — **{br.normalized_branch_name}**: Closing Rank **{int(cut.closing_rank):,}** ({cut.category_code})"
                            + (f", Tuition: ₹{int(mf):,}/yr" if mf else "")
                            for cut, col, br, mf, eff_dist in top_rows
                        ]
                        reply = (
                            f"Verified Round 1 (2026) options with closing rank ≥ **{rank_val:,}**{budget_txt} (category `{cat_input}`):\n\n"
                            + "\n".join(lines)
                            + "\n\nUse the **Recommender** or **Predict Colleges** page to customize fees, SNQ, and districts!"
                        )
                else:
                    reply = (
                        f"ವರ್ಗ `{cat_input}` ನಲ್ಲಿ ಶ್ರೇಣಿ **{rank_val:,}** ಕ್ಕೆ ನೇರ ಹೊಂದಾಣಿಕೆ ಕಂಡುಬಂದಿಲ್ಲ — ಶಾಖೆ ಅಥವಾ ಜಿಲ್ಲಾ ಫಿಲ್ಟರ್ ಬದಲಿಸಿ ನೋಡಿ."
                        if is_kn else
                        f"No verified records matched rank **{rank_val:,}** under `{cat_input}` with those filters. Try widening your branch or district choice on **Predict Colleges**."
                    )
                return finish(ChatResponse(
                    reply=reply,
                    intent="rank_lookup",
                    source_mode="database",
                    grounded_data={"rank": rank_val, "category": cat_input, "matches": len(top_rows)},
                    suggested_questions=cls._default_suggestions(lang)[:3],
                ))

        # 6. Lowest fee / budget fit
        if any(w in lower for w in ["lowest fee", "cheapest", "lowest tuition", "minimum fee", "least expensive", "low fee", "budget", "ಕಡಿಮೆ ವಾರ್ಷಿಕ ಶುಲ್ಕ", "ಕಡಿಮೆ ಬೋಧನಾ ಶುಲ್ಕ", "ಕಡಿಮೆ ಶುಲ್ಕ"]):
            if latest_items and not any(w in lower for w in ["all colleges", "karnataka", "in database", "overall", "ಯಾವ ಕಾಲೇಜುಗಳಲ್ಲಿ"]):
                sorted_by_fee = sorted(latest_items, key=lambda x: x.estimated_annual_cost)
                cheapest = sorted_by_fee[0]
                if is_kn:
                    reply = (
                        f"ನಿಮ್ಮ ಶಿಫಾರಸುಗಳಲ್ಲಿ **{cheapest.college.official_name}** ({cheapest.branch.normalized_branch_name}) "
                        f"ಅತ್ಯಂತ ಕಡಿಮೆ ವಾರ್ಷಿಕ ವೆಚ್ಚವನ್ನು (**₹{int(cheapest.estimated_annual_cost):,}**/ವರ್ಷ) ಹೊಂದಿದೆ.\n\n"
                        + "\n".join(f"- **{it.college.official_name}** ({it.branch.normalized_branch_name}): ₹{int(it.estimated_annual_cost):,}/ವರ್ಷ" for it in sorted_by_fee)
                    )
                else:
                    reply = (
                        f"Among your recommended options, **{cheapest.college.official_name}** ({cheapest.branch.normalized_branch_name}) "
                        f"has the lowest estimated annual cost at **₹{int(cheapest.estimated_annual_cost):,}** per year (`{latest_run.budget_scope}`):\n\n"
                        + "\n".join(f"- **{it.college.official_name}** ({it.branch.normalized_branch_name}): ₹{int(it.estimated_annual_cost):,}/year" for it in sorted_by_fee)
                    )
            else:
                low_rows = (
                    db.query(College.college_code, College.official_name, College.district, func.min(CollegeFee.tuition_fee).label("min_fee"))
                    .join(CollegeFee, College.id == CollegeFee.college_id)
                    .filter(CollegeFee.tuition_fee > 0)
                    .group_by(College.id)
                    .order_by(func.min(CollegeFee.tuition_fee).asc(), College.college_code.asc())
                    .limit(6)
                    .all()
                )
                min_overall = int(low_rows[0].min_fee) if low_rows else 0
                if is_kn:
                    fee_lines = "\n".join(f"- **{r.official_name}** (`{r.college_code}`, {r.district}): **₹{int(r.min_fee):,}**/ವರ್ಷ" for r in low_rows)
                    reply = f"ಡೇಟಾಬೇಸ್ ಪ್ರಕಾರ, ವಾರ್ಷಿಕ ಸರ್ಕಾರಿ ಕೋಟಾ ಬೋಧನಾ ಶುಲ್ಕ **₹{min_overall:,}** ರಿಂದ ಪ್ರಾರಂಭವಾಗುತ್ತದೆ:\n\n{fee_lines}"
                else:
                    fee_lines = "\n".join(f"- **{r.official_name}** (`{r.college_code}`, {r.district}): **₹{int(r.min_fee):,}**/year govt tuition" for r in low_rows)
                    reply = f"Based on verified records in our database, annual Government Quota tuition starts at **₹{min_overall:,}**:\n\n{fee_lines}"
            return finish(ChatResponse(
                reply=reply,
                intent="lowest_fee",
                source_mode="database",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 7. District college listing (uses effective district matching across all 242 records)
        district_match = cls._extract_district(db, cleaned_text)
        if district_match and any(w in lower for w in ["college", "colleges", "list", "show", "in ", "from ", "near ", "ಕಾಲೇಜು"]):
            all_cols = db.query(College).order_by(College.college_code.asc()).all()
            dist_colleges = [
                c for c in all_cols
                if RecommendationEngine._district_matches(
                    district_match,
                    RecommendationEngine._resolve_effective_district(c.district, c.address, c.official_name),
                )
            ]
            if dist_colleges:
                sample = "\n".join(f"- **{c.official_name}** (`{c.college_code}`, {c.college_type}) — {cls._format_location(c)}" for c in dist_colleges[:8])
                if is_kn:
                    more = f"\n\n*(ಒಟ್ಟು {len(dist_colleges)} ಕಾಲೇಜುಗಳಲ್ಲಿ 8 ತೋರಿಸಲಾಗಿದೆ.)*" if len(dist_colleges) > 8 else ""
                    reply = f"**{district_match}** ನಲ್ಲಿ **{len(dist_colleges)}** ಎಂಜಿನಿಯರಿಂಗ್ ಕಾಲೇಜುಗಳು ಕಂಡುಬಂದಿವೆ:\n\n{sample}{more}"
                else:
                    more = f"\n\n*(Showing 8 of {len(dist_colleges)} colleges — view all in **College Explorer**.)*" if len(dist_colleges) > 8 else ""
                    reply = f"Found **{len(dist_colleges)}** engineering colleges in **{district_match}**:\n\n{sample}{more}"
                return finish(ChatResponse(
                    reply=reply,
                    intent="district_colleges_lookup",
                    source_mode="database",
                    grounded_data={"district": district_match, "count": len(dist_colleges)},
                    suggested_questions=cls._default_suggestions(lang)[:3],
                ))

        # 7b. Dataset overview & round coverage queries
        if any(w in lower for w in ["how many colleges", "total colleges", "how many cutoffs", "what data", "dataset", "round 2", "round 1", "which round", "database stats", "ಎಷ್ಟು ಕಾಲೇಜು", "ಡೇಟಾಸೆಟ್"]):
            return finish(cls._answer_dataset_overview(db, language=lang))

        # 7c. Quota-specific college search (e.g. SNQ / COMEDK / Management seats across colleges)
        if any(w in lower for w in ["which college", "colleges have", "colleges with", "colleges offer", "seats for", "snq seats", "snq fee", "comedk seats", "management seats"]):
            quota_resp = cls._answer_quota_colleges_query(db, cleaned_text, lower, language=lang)
            if quota_resp:
                return finish(quota_resp)

        # 8. Branch Differences (General AI + DB context)
        if ("difference" in lower or "compare" in lower or "vs" in lower or "ವ್ಯತ್ಯಾಸ" in lower) and any(
            b in lower for b in ["cse", "ece", "ise", "aiml", "ai", "eee", "mechanical", "civil"]
        ):
            if is_kn:
                reply = (
                    "### ಕರ್ನಾಟಕದಲ್ಲಿ ಎಂಜಿನಿಯರಿಂಗ್ ವಿಭಾಗಗಳ ನಡುವಿನ ವ್ಯತ್ಯಾಸ:\n\n"
                    "- **Computer Science & Engineering (CSE):** ಕಂಪ್ಯೂಟಿಂಗ್ ಮೂಲಭೂತ ತತ್ವಗಳು, ಅಲ್ಗಾರಿದಮ್‌ಗಳು, ಸಾಫ್ಟ್‌ವೇರ್ ಅಭಿವೃದ್ಧಿ ಮತ್ತು ಕಂಪ್ಯೂಟರ್ ಆರ್ಕಿಟೆಕ್ಚರ್.\n"
                    "- **Information Science & Engineering (ISE):** ಸಾಫ್ಟ್‌ವೇರ್ ಎಂಜಿನಿಯರಿಂಗ್, ಡೇಟಾಬೇಸ್ ಮತ್ತು ನೆಟ್‌ವರ್ಕಿಂಗ್ ಮೇಲೆ ಒತ್ತು; ಉದ್ಯೋಗಾವಕಾಶಗಳು CSE ಗೆ ಸಮಾನವಾಗಿವೆ.\n"
                    "- **Artificial Intelligence & Machine Learning (AIML):** ಸ್ಟ್ಯಾಟಿಸ್ಟಿಕಲ್ ಲರ್ನಿಂಗ್, ನ್ಯೂರಲ್ ನೆಟ್‌ವರ್ಕ್‌ಗಳು, ಕಂಪ್ಯೂಟರ್ ವಿಷನ್ ಮತ್ತು NLP.\n"
                    "- **Electronics & Communication Engineering (ECE):** ಸಿಗ್ನಲ್ ಪ್ರೊಸೆಸಿಂಗ್, ಎಂಬೆಡೆಡ್ ಸಿಸ್ಟಮ್ಸ್, VLSI ಮತ್ತು ಟೆಲಿಕಮ್ಯುನಿಕೇಷನ್.\n"
                    "- **Electrical & Electronics Engineering (EEE):** ಪವರ್ ಸಿಸ್ಟಮ್ಸ್, ಕಂಟ್ರೋಲ್ ಎಲೆಕ್ಟ್ರಾನಿಕ್ಸ್ ಮತ್ತು ಎಲೆಕ್ಟ್ರಿಕ್ ಡ್ರೈವ್ಸ್.\n"
                    "- **Civil & Mechanical Engineering:** ರಚನಾತ್ಮಕ ವಿನ್ಯಾಸ, ಥರ್ಮೋಡೈನಾಮಿಕ್ಸ್ ಮತ್ತು ಉತ್ಪಾದನೆ."
                )
            else:
                reply = (
                    "### Understanding Engineering Branches:\n\n"
                    "- **Computer Science & Engineering (CSE):** Core computing fundamentals, algorithms, software development, data structures, and computer architecture.\n"
                    "- **Information Science & Engineering (ISE):** Very similar to CSE with strong focus on software systems, databases, and networking; placement opportunities are largely equivalent.\n"
                    "- **Artificial Intelligence & Machine Learning (AIML):** Blends CS foundations with statistical learning, neural networks, computer vision, and NLP.\n"
                    "- **Electronics & Communication Engineering (ECE):** Bridges hardware and software — digital signal processing, embedded systems, VLSI design, and telecommunications.\n"
                    "- **Electrical & Electronics Engineering (EEE):** Power systems, control electronics, EVs, and renewable power infrastructure.\n"
                    "- **Civil & Mechanical Engineering:** Foundational branches focused on structural engineering, thermodynamics, robotics, and manufacturing."
                )
            return finish(ChatResponse(
                reply=reply,
                intent="branch_difference",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ), topic="branch_difference")

        # 9. Closing rank meaning
        if any(w in lower for w in ["closing rank", "historical rank", "what does cutoff mean", "cutoff meaning", "how do cutoffs", "ಮುಕ್ತಾಯ ಶ್ರೇಣಿ", "ಕಟ್-ಆಫ್ ಎಂದರೇನು"]):
            if is_kn:
                reply = (
                    "### KCET ಐತಿಹಾಸಿಕ ಮುಕ್ತಾಯ ಶ್ರೇಣಿ (Closing Rank) ಎಂದರೇನು?\n\n"
                    "1. **ಸಂಖ್ಯಾ ನಿಯಮ:** KCET ನಲ್ಲಿ **ಕಡಿಮೆ ಸಂಖ್ಯಾ ಶ್ರೇಣಿ ಉತ್ತಮವಾಗಿರುತ್ತದೆ** (ಉದಾ: ಶ್ರೇಣಿ 1,500 > ಶ್ರೇಣಿ 15,000).\n"
                    "2. **ಮುಕ್ತಾಯ ಶ್ರೇಣಿ:** ಸುತ್ತು 1 ಹಂಚಿಕೆಯಲ್ಲಿ ಆ ಕಾಲೇಜು, ವಿಭಾಗ ಮತ್ತು ವರ್ಗದಲ್ಲಿ ಸೀಟು ಪಡೆದ *ಕೊನೆಯ ವಿದ್ಯಾರ್ಥಿಯ* ಶ್ರೇಣಿ.\n"
                    "3. **ಮೌಲ್ಯಮಾಪನ:** `student_rank <= closing_rank` (ಕಟ್-ಆಫ್ ಮಿತಿಯೊಳಗೆ) ಮತ್ತು `+15%` ವರೆಗೆ (ಸ್ಪರ್ಧಾತ್ಮಕ ಆಯ್ಕೆ)."
                )
            else:
                reply = (
                    "### What is a KCET Historical Closing Rank?\n\n"
                    "1. **Numerical Rule:** In KCET, a **lower numerical rank is better** (e.g., Rank 1,500 is stronger than Rank 15,000).\n"
                    "2. **Closing Rank Threshold:** It is the rank of the *last student* allotted a seat in that branch, college, and category (Round 1, 2026 Rest of Karnataka).\n"
                    "3. **How Grow With Gyan Evaluates It:**\n"
                    "   - **Historically within cutoff:** `student_rank <= closing_rank`\n"
                    "   - **Competitive option:** within `+15%` above closing rank (`student_rank <= closing_rank * 1.15`)"
                )
            return finish(ChatResponse(
                reply=reply,
                intent="closing_rank_definition",
                source_mode="database",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 10. Category & Reservation queries
        specific_cat = cls._extract_category(db, text)
        if specific_cat or any(w in lower for w in ["category", "reservation", "quota", "ವರ್ಗ", "ಮೀಸಲಾತಿ", "ಕೋಟಾ"]):
            active_cat = latest_run.category_code if latest_run else (student_profile.category_code if student_profile else None)
            lookup_code = specific_cat or active_cat
            cat_rows: List[Category] = []
            if lookup_code:
                cat_rows = db.query(Category).filter(Category.category_code.in_(get_matching_categories(lookup_code))).all()

            if is_kn:
                lines = ["### KCET ಮೀಸಲಾತಿ ವರ್ಗಗಳು (37 ಅಧಿಕೃತ KEA ಕೋಡ್‌ಗಳು):\n"]
                if active_cat:
                    lines.append(f"- **ನಿಮ್ಮ ಸಕ್ರಿಯ ವರ್ಗ:** `{active_cat}`")
                if cat_rows:
                    for cr in cat_rows[:6]:
                        lines.append(f"- `{cr.category_code}` — **{cr.category_name}**: {cr.description}")
                else:
                    lines.append("- **ಮುಖ್ಯ ವರ್ಗಗಳು:** **GM**, **1G/1K/1R**, **2A, 2B, 3A, 3B**, **SC (S1–S4)**, ಮತ್ತು **ST** (`G` = ಸಾಮಾನ್ಯ, `K` = ಕನ್ನಡ ಮಾಧ್ಯಮ, `R` = ಗ್ರಾಮೀಣ).")
            else:
                lines = ["### KCET Reservation Categories (37 Official KEA Codes):\n"]
                if active_cat:
                    lines.append(f"- **Your Active Category:** `{active_cat}`")
                if cat_rows:
                    for cr in cat_rows[:6]:
                        lines.append(f"- `{cr.category_code}` — **{cr.category_name}**: {cr.description}")
                else:
                    lines.append("- **Main Categories:** **GM** (General Merit), **1G/1K/1R**, **2A, 2B, 3A, 3B**, **SC (S1–S4)**, and **ST** (`G` = General, `K` = Kannada Medium, `R` = Rural).")
            return finish(ChatResponse(
                reply="\n".join(lines),
                intent="category_meaning",
                source_mode="database",
                grounded_data={"category_looked_up": lookup_code},
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 11. Fewer than 5 recommendations
        if any(w in lower for w in ["fewer", "not receive five", "only 1", "only 2", "only 3", "only 4", "no recommendations", "why less", "ಕಡಿಮೆ ಆಯ್ಕೆ"]):
            reply = (
                "### 5 ಕ್ಕಿಂತ ಕಡಿಮೆ ಶಿಫಾರಸುಗಳು ಏಕೆ ಕಾಣಿಸಬಹುದು:\n\n"
                "- ನಿಮ್ಮ ನಿಖರ ಶ್ರೇಣಿ, ಮೀಸಲಾತಿ ವರ್ಗ ಮತ್ತು ಬಜೆಟ್ ಮಿತಿಗೆ ಹೊಂದಾಣಿಕೆಯಾಗುವ ಕಾಲೇಜುಗಳನ್ನು ಮಾತ್ರ ತೋರಿಸಲಾಗುತ್ತದೆ.\n"
                "- ಹೆಚ್ಚಿನ ಫಲಿತಾಂಶಗಳಿಗಾಗಿ, **ಕಾಲೇಜು ಭವಿಷ್ಯ** ಪುಟದಲ್ಲಿ ಇನ್ನಷ್ಟು ವಿಭಾಗಗಳನ್ನು ಆಯ್ಕೆಮಾಡಿ ಅಥವಾ ಬಜೆಟ್ ಮಿತಿಯನ್ನು ಸರಿಹೊಂದಿಸಿ."
                if is_kn else
                "### Why Fewer Than 5 Recommendations May Appear:\n\n"
                "- Recommendations strictly respect your KCET rank, exact reservation category, selected branches, and annual budget.\n"
                "- To see more options, try selecting additional branches or adjusting your budget scope on **Predict Colleges**."
            )
            return finish(ChatResponse(
                reply=reply,
                intent="fewer_recommendations",
                source_mode="database",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 12. Hostel, Mess & Tuition vs Total Cost
        if any(w in lower for w in ["hostel", "mess", "living", "accommodation", "food", "tuition fee and total", "tuition_only", "total_annual", "ಹಾಸ್ಟೆಲ್", "ಮೆಸ್", "ಜೀವನ ವೆಚ್ಚ"]):
            sample_fee = db.query(CollegeFee).first()
            mandatory = int(sample_fee.mandatory_annual_fees) if sample_fee and sample_fee.mandatory_annual_fees else 20000
            hostel = int(sample_fee.hostel_fee) if sample_fee and sample_fee.hostel_fee else 45000
            mess = int(sample_fee.mess_fee) if sample_fee and sample_fee.mess_fee else 35000
            other = int(sample_fee.other_annual_cost) if sample_fee and sample_fee.other_annual_cost else 10000
            living_total = hostel + mess + other
            if is_kn:
                reply = (
                    "### ಬೋಧನಾ ಶುಲ್ಕ vs ಒಟ್ಟು ವಾರ್ಷಿಕ ವೆಚ್ಚ:\n\n"
                    f"- **ಬೋಧನಾ ಶುಲ್ಕ ಮಾತ್ರ (`tuition_only`):** ಬೋಧನಾ ಶುಲ್ಕ + ಕಡ್ಡಾಯ ಶುಲ್ಕ (₹{mandatory:,}/ವರ್ಷ).\n"
                    f"- **ಒಟ್ಟು ವಾರ್ಷಿಕ ವೆಚ್ಚ (`total_annual`):** ಇದರ ಜೊತೆಗೆ ಪ್ರಮಾಣಿತ ವಸತಿ ಅಂದಾಜು ₹{living_total:,}/ವರ್ಷ (ಹಾಸ್ಟೆಲ್ ₹{hostel:,} + ಮೆಸ್ ₹{mess:,} + ಇತರೆ ₹{other:,})."
                )
            else:
                reply = (
                    "### Tuition Fee vs. Total Annual Cost:\n\n"
                    f"- **Tuition Only (`tuition_only`):** Government-quota tuition + standard mandatory fees (₹{mandatory:,}/year).\n"
                    f"- **Total Annual Cost (`total_annual`):** Adds standardized living defaults of ₹{living_total:,}/year (Hostel ₹{hostel:,} + Mess ₹{mess:,} + Other ₹{other:,})."
                )
            return finish(ChatResponse(
                reply=reply,
                intent="hostel_fee_info",
                source_mode="database",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 13. How to compare colleges
        if any(w in lower for w in ["compare", "comparison", "side by side", "ಹೋಲಿಕೆ", "ಹೋಲಿಸಿ"]):
            reply = (
                "### ಕಾಲೇಜುಗಳನ್ನು ಹೋಲಿಸುವುದು ಹೇಗೆ:\n1. **ಶಿಫಾರಸು ಫಲಿತಾಂಶಗಳು** ಅಥವಾ **ಕಾಲೇಜು ಅನ್ವೇಷಕ** ದಲ್ಲಿ **ಹೋಲಿಸಿ** ಕ್ಲಿಕ್ ಮಾಡಿ (ಗರಿಷ್ಠ 5).\n2. **ಕಾಲೇಜುಗಳ ಹೋಲಿಕೆ** ಪುಟದಲ್ಲಿ ಕಟ್-ಆಫ್ ಮತ್ತು ಶುಲ್ಕ ಚಾರ್ಟ್‌ಗಳನ್ನು ನೋಡಿ."
                if is_kn else
                "### How to Compare Colleges:\n1. Click **Compare** on any card in **Prediction Results** or **College Explorer** (up to 5).\n2. Open the **Compare** page to view side-by-side cutoff and tuition charts."
            )
            return finish(ChatResponse(
                reply=reply,
                intent="comparison_guidance",
                source_mode="general_ai",
                suggested_questions=cls._default_suggestions(lang)[:3],
            ))

        # 14. Smart General AI Knowledge / Open-Ended Handler (NO database-failure refusal!)
        return finish(cls._general_ai_fallback(text, lower, ctx, lang))
