
import sqlite3
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/profiles", tags=["Profiles"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


class UserProfile(BaseModel):
    user_id: str
    name: str
    address: str
    city: str
    diet: str
    allergens: list[str] = []
    budget: float = Field(default=500, gt=0)


@router.post("/")
def create_profile(profile: UserProfile):
    if profile.diet not in ["veg", "jain", "eggetarian", "nonveg"]:
        raise HTTPException(status_code=400, detail="Invalid diet type")

    conn = get_db()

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
    conn.close()

    return {"message": "Profile saved successfully"}


@router.get("/{user_id}")
def get_profile(user_id: str):
    conn = get_db()

    profile = conn.execute(
        "SELECT * FROM profiles WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    conn.close()

    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    result = dict(profile)
    result["allergens"] = json.loads(result["allergens"])

    return result
