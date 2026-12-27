
import sqlite3
import json
import hashlib

from pathlib import Path
from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

router = APIRouter(prefix="/profiles", tags=["Profiles"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"

security = HTTPBearer(auto_error=False)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Bearer token required"
        )

    token_hash = hashlib.sha256(
        credentials.credentials.encode()
    ).hexdigest()

    conn = get_db()

    try:
        user = conn.execute(
            "SELECT user_id FROM eval_tokens WHERE token_hash = ?",
            (token_hash,)
        ).fetchone()
    finally:
        conn.close()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid token"
        )

    return user["user_id"]


class UserProfile(BaseModel):
    user_id: str
    name: str
    address: str
    city: str
    diet: str
    allergens: list[str] = Field(default_factory=list)
    budget: float = Field(default=500, gt=0)


@router.post("/")
def create_profile(
    profile: UserProfile,
    authenticated_user_id: str = Depends(get_current_user)
):
    if profile.user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only create or update your own profile"
        )

    if profile.diet not in ["veg", "jain", "eggetarian", "nonveg"]:
        raise HTTPException(
            status_code=400,
            detail="Invalid diet type"
        )

    conn = get_db()

    try:
        conn.execute("""
            INSERT OR REPLACE INTO profiles
            (user_id, name, address, city, diet, allergens, budget)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            profile.user_id,
            profile.name,
            profile.address,
            profile.city,
            profile.diet,
            json.dumps(profile.allergens),
            profile.budget
        ))

        conn.commit()
    finally:
        conn.close()

    return {"message": "Profile saved successfully"}


@router.get("/{user_id}")
def get_profile(
    user_id: str,
    authenticated_user_id: str = Depends(get_current_user)
):
    if user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only access your own profile"
        )

    conn = get_db()

    try:
        profile = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (user_id,)
        ).fetchone()
    finally:
        conn.close()

    if not profile:
        raise HTTPException(
            status_code=404,
            detail="Profile not found"
        )

    result = dict(profile)
    result["allergens"] = json.loads(result["allergens"])

    return result
