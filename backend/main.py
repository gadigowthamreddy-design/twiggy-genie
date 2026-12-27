
import sqlite3
import json
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query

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
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# REGISTER ROUTERS
app.include_router(cart_router)
app.include_router(profile_router)
app.include_router(orders_router)


# HOME
@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie!",
        "status": "Backend is running"
    }


# HEALTH CHECK
@app.get("/health")
def health():
    return {"status": "healthy"}


# SEARCH RESTAURANTS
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
            query += " AND price_band <= ?"
            params.append(max_price)

        if veg_only:
            query += """
                AND EXISTS (
                    SELECT 1 FROM dishes
                    WHERE dishes.restaurant_id = restaurants.id
                    AND dishes.veg_type = 'veg'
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


# GET RESTAURANT MENU
@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str):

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
            item["allergens"] = json.loads(item["allergens"])
            item["jain_friendly"] = bool(item["jain_friendly"])
            menu.append(item)

        return {
            "restaurant": dict(restaurant),
            "menu_count": len(menu),
            "menu": menu
        }

    finally:
        conn.close()
