import os
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .core.config import settings
from .core.database import Base, engine, SessionLocal
from .models import College
from .services.data_loader import init_database
from .services.nirf_importer import sync_nirf_metrics
from .api import auth, profile, recommendations, colleges, saved_colleges, chat, admin, meta

# Ensure tables exist and seed initial records if running against an empty database
Base.metadata.create_all(bind=engine)
_repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_db = SessionLocal()
try:
    if _db.query(College).count() == 0 and os.path.exists(os.path.join(_repo_root, "PROF_CODE_E_R_15072026english (1).pdf")):
        init_database(_db, _repo_root)
    if _db.query(College).count() > 0:
        sync_nirf_metrics(_db)
finally:
    _db.close()

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="A student-focused engineering admission guidance platform for rural Karnataka using deterministic rule-based predictions from verified KCET cutoffs, branch options, and fee records."
)

# CORS Middleware (avoid allow_credentials=True paired with wildcard '*')
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials="*" not in settings.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API Routers
app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(profile.router, prefix=settings.API_PREFIX)
app.include_router(recommendations.router, prefix=settings.API_PREFIX)
app.include_router(colleges.router, prefix=settings.API_PREFIX)
app.include_router(saved_colleges.router, prefix=settings.API_PREFIX)
app.include_router(chat.router, prefix=settings.API_PREFIX)
app.include_router(admin.router, prefix=settings.API_PREFIX)
app.include_router(meta.router, prefix=settings.API_PREFIX)

@app.get("/")
@app.get("/api")
def api_root():
    return {
        "status": "running",
        "platform": "Grow With Gyan API",
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/api/health",
    }

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "platform": "Grow With Gyan",
        "version": settings.APP_VERSION,
        "engine": "Deterministic Rule-Based Admission Predictor",
        "data_source": "KEA UGCET-2026 Rest of Karnataka Cut-Offs & Fee Matrix"
    }

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # Safe error message without exposing database credentials
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred. Please try again or contact support."}
    )
