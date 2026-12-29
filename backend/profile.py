
import sqlite3
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from auth import get_current_user


router = APIRouter(prefix="/profiles", tags=["Profiles"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


class UserProfile(BaseModel):
    user_id: str
    name: str = Field(min_length=1)
    address: str = Field(min_length=1)
    city: str = Field(min_length=1)
    diet: str
    allergens: list[str] = Field(default_factory=list)
    budget: float = Field(default=500, gt=0)


def verify_user(requested_user_id, authenticated_user_id):
    if requested_user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only access your own profile."
        )


@router.post("/")
def create_profile(
    profile: UserProfile,
    authenticated_user_id: str = Depends(get_current_user)
):
    verify_user(profile.user_id, authenticated_user_id)

    diet = profile.diet.strip().lower()

    allowed_diets = [
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    if diet not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Invalid diet type. Choose veg, jain, eggetarian, or nonveg."
        )

    name = profile.name.strip()
    address = profile.address.strip()
    city = profile.city.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Name is required."
        )

    if not address:
        raise HTTPException(
            status_code=400,
            detail="Address is required."
        )

    if not city:
        raise HTTPException(
            status_code=400,
            detail="City is required."
        )

    allergens_json = json.dumps(profile.allergens)

    conn = get_db()

    try:
        conn.execute(
            """
            INSERT INTO profiles
            (user_id, name, address, city, diet, allergens, budget)
            VALUES (?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(user_id) DO UPDATE SET
                name = excluded.name,
                address = excluded.address,
                city = excluded.city,
                diet = excluded.diet,
                allergens = excluded.allergens,
                budget = excluded.budget
            """,
            (
                authenticated_user_id,
                name,
                address,
                city,
                diet,
                allergens_json,
                profile.budget
            )
        )

        conn.commit()

        return {
            "message": "Profile saved successfully.",
            "user_id": authenticated_user_id
        }

    except sqlite3.Error as error:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to save profile."
        ) from error

    finally:
        conn.close()


@router.get("/{user_id}")
def get_profile(
    user_id: str,
    authenticated_user_id: str = Depends(get_current_user)
):
    verify_user(user_id, authenticated_user_id)

    conn = get_db()

    try:
        profile = conn.execute(
            """
            SELECT
                user_id,
                name,
                address,
                city,
                diet,
                allergens,
                budget
            FROM profiles
            WHERE user_id = ?
            """,
            (authenticated_user_id,)
        ).fetchone()

        if profile is None:
            raise HTTPException(
                status_code=404,
                detail="Profile not found."
            )

        result = dict(profile)

        try:
            result["allergens"] = json.loads(
                result["allergens"] or "[]"
            )
        except (json.JSONDecodeError, TypeError):
            result["allergens"] = []

        return result

    except HTTPException:
        raise

    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve profile."
        ) from error

    finally:
        conn.close()
