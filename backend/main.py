
import sqlite3
import json
import secrets
import hashlib
import uuid

from pathlib import Path
from typing import Optional, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from database import initialize_database
from cart import router as cart_router
from profile import router as profile_router
from orders import router as orders_router


app = FastAPI(
    title="Twiggy Genie API",
    description="AI Food Ordering Platform",
    version="1.0.0"
)

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@app.on_event("startup")
def startup():
    initialize_database()

    conn = get_db()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS eval_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
    finally:
        conn.close()


class EvalProfile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    budget: float = Field(default=500, gt=0)


app.include_router(cart_router)
app.include_router(profile_router)
app.include_router(orders_router)


@app.post("/api/eval/token")
def create_eval_token(profile: EvalProfile):
    user_id = "eval_" + uuid.uuid4().hex
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        conn.execute("""
            INSERT INTO profiles
            (user_id, name, address, city, diet, allergens, budget)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            "Evaluation User",
            profile.city,
            profile.city,
            profile.diet,
            json.dumps(profile.allergens),
            profile.budget
        ))

        conn.execute("""
            INSERT INTO eval_tokens (token_hash, user_id)
            VALUES (?, ?)
        """, (token_hash, user_id))

        conn.commit()

        return {
            "user_id": user_id,
            "token": token
        }

    except sqlite3.Error as error:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not create evaluation token"
        ) from error

    finally:
        conn.close()


@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie!",
        "status": "Backend is running"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/restaurants")
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = Query(None, ge=0, le=5),
    max_price: Optional[float] = Query(None, ge=0, le=4),
    veg_only: bool = False
):
    conn = get_db()

    try:
        query = "SELECT * FROM restaurants WHERE 1=1"
        params = []

        if city:
            query += " AND LOWER(city) = LOWER(?)"
            params.append(city)

        if cuisine:
            query += " AND LOWER(cuisine) = LOWER(?)"
            params.append(cuisine)

        if min_rating is not None:
            query += " AND rating >= ?"
            params.append(min_rating)

        if max_price is not None:
            query += " AND CAST(price_band AS REAL) <= ?"
            params.append(max_price)

        if veg_only:
            query += """
                AND EXISTS (
                    SELECT 1 FROM dishes
                    WHERE dishes.restaurant_id = restaurants.id
                    AND LOWER(dishes.veg_type) = 'veg'
                )
            """

        query += " ORDER BY rating DESC"

        rows = conn.execute(query, params).fetchall()

        return {
            "count": len(rows),
            "restaurants": [dict(row) for row in rows]
        }

    finally:
        conn.close()


@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: int):
    conn = get_db()

    try:
        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id,)
        ).fetchone()

        if not restaurant:
            raise HTTPException(
                status_code=404,
                detail="Restaurant not found"
            )

        dishes = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ?",
            (restaurant_id,)
        ).fetchall()

        menu = []

        for dish in dishes:
            item = dict(dish)

            try:
                item["allergens"] = json.loads(
                    item["allergens"] or "[]"
                )
            except (json.JSONDecodeError, TypeError):
                item["allergens"] = []

            item["jain_friendly"] = bool(item["jain_friendly"])
            menu.append(item)

        return {
            "restaurant": dict(restaurant),
            "menu_count": len(menu),
            "menu": menu
        }

    finally:
        conn.close()
