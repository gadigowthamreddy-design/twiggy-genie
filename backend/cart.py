
import sqlite3
import json
import hashlib

from pathlib import Path

from fastapi import (
    APIRouter,
    HTTPException,
    Depends
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

router = APIRouter(prefix="/cart", tags=["Cart"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"

security = HTTPBearer(auto_error=False)


# DATABASE CONNECTION
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# BEARER TOKEN AUTHENTICATION
def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication token required."
        )

    token = credentials.credentials
    token_hash = hashlib.sha256(token.encode()).hexdigest()

    conn = get_db()

    try:
        # Find user associated with token
        user = conn.execute("""
            SELECT user_id
            FROM eval_tokens
            WHERE token_hash = ?
        """, (token_hash,)).fetchone()

        if not user:
            raise HTTPException(
                status_code=401,
                detail="Invalid authentication token."
            )

        return user["user_id"]

    finally:
        conn.close()


# VERIFY USER OWNERSHIP
def verify_user(requested_user_id, authenticated_user_id):

    if requested_user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's cart."
        )


# REQUEST MODELS
class CartItem(BaseModel):
    user_id: str = Field(min_length=1)
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PreviewRequest(BaseModel):
    user_id: str = Field(min_length=1)


# NORMALIZE ALLERGEN NAMES
def normalize_allergen(name):
    name = name.strip().lower()

    if name == "peanuts":
        return "peanut"

    return name


# FOOD SAFETY CHECK
def check_food_safety(dish, profile):

    diet = profile["diet"].lower()

    if diet == "veg" and dish["veg_type"] != "veg":
        return "This dish is not suitable for vegetarian users."

    if diet == "jain" and not dish["jain_friendly"]:
        return "This dish is not Jain-friendly."

    if diet == "eggetarian" and dish["veg_type"] == "nonveg":
        return "Non-vegetarian dishes are not allowed for eggetarian users."

    user_allergens = json.loads(profile["allergens"] or "[]")
    dish_allergens = json.loads(dish["allergens"] or "[]")

    user_allergens = {
        normalize_allergen(a) for a in user_allergens
    }

    dish_allergens = {
        normalize_allergen(a) for a in dish_allergens
    }

    matched = user_allergens.intersection(dish_allergens)

    if matched:
        return "Allergy warning! Dish contains: " + ", ".join(sorted(matched))

    return None


# ADD ITEM TO CART
@router.post("/add")
def add_to_cart(
    item: CartItem,
    authenticated_user_id: str = Depends(get_current_user)
):

    verify_user(item.user_id, authenticated_user_id)

    conn = get_db()

    try:
        profile = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not profile:
            raise HTTPException(
                status_code=404,
                detail="Please create your profile before adding food."
            )

        dish = conn.execute(
            "SELECT * FROM dishes WHERE id = ?",
            (item.dish_id,)
        ).fetchone()

        if not dish:
            raise HTTPException(
                status_code=404,
                detail="Dish not found."
            )

        error = check_food_safety(dish, profile)

        if error:
            raise HTTPException(status_code=400, detail=error)

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not cart:
            cursor = conn.execute(
                "INSERT INTO carts (user_id) VALUES (?)",
                (authenticated_user_id,)
            )
            cart_id = cursor.lastrowid
        else:
            cart_id = cart["id"]

        existing = conn.execute("""
            SELECT id, quantity
            FROM cart_items
            WHERE cart_id = ? AND dish_id = ?
        """, (cart_id, item.dish_id)).fetchone()

        if existing:
            new_quantity = existing["quantity"] + item.quantity

            if new_quantity > 20:
                raise HTTPException(
                    status_code=400,
                    detail="Maximum quantity allowed is 20."
                )

            conn.execute("""
                UPDATE cart_items
                SET quantity = ?
                WHERE id = ?
            """, (new_quantity, existing["id"]))

        else:
            conn.execute("""
                INSERT INTO cart_items
                (cart_id, dish_id, quantity)
                VALUES (?, ?, ?)
            """, (cart_id, item.dish_id, item.quantity))

        conn.commit()

        return {
            "message": "Item added safely to cart",
            "dish_id": item.dish_id,
            "quantity": item.quantity
        }

    finally:
        conn.close()


# VIEW CART
@router.get("/{user_id}")
def view_cart(
    user_id: str,
    authenticated_user_id: str = Depends(get_current_user)
):

    verify_user(user_id, authenticated_user_id)

    conn = get_db()

    try:
        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not cart:
            return {"items": [], "total": 0}

        rows = conn.execute("""
            SELECT
                d.id,
                d.name,
                d.price,
                ci.quantity,
                (d.price * ci.quantity) AS subtotal
            FROM cart_items ci
            JOIN dishes d ON d.id = ci.dish_id
            WHERE ci.cart_id = ?
        """, (cart["id"],)).fetchall()

        items = [dict(row) for row in rows]
        total = sum(row["subtotal"] for row in items)

        return {
            "items": items,
            "total": round(total, 2)
        }

    finally:
        conn.close()


# PREVIEW ORDER
@router.post("/preview")
def preview_order(
    request: PreviewRequest,
    authenticated_user_id: str = Depends(get_current_user)
):

    verify_user(request.user_id, authenticated_user_id)

    conn = get_db()

    try:
        profile = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not profile:
            raise HTTPException(
                status_code=404,
                detail="User profile not found."
            )

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not cart:
            raise HTTPException(
                status_code=400,
                detail="Your cart is empty."
            )

        rows = conn.execute("""
            SELECT
                d.id AS dish_id,
                d.name AS dish_name,
                d.veg_type,
                d.jain_friendly,
                d.allergens,
                d.price,
                d.prep_minutes,
                d.restaurant_id,
                r.name AS restaurant_name,
                r.city AS restaurant_city,
                r.is_open,
                ci.quantity
            FROM cart_items ci
            JOIN dishes d ON d.id = ci.dish_id
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE ci.cart_id = ?
        """, (cart["id"],)).fetchall()

        if not rows:
            raise HTTPException(
                status_code=400,
                detail="Your cart is empty."
            )

        restaurant_ids = {
            row["restaurant_id"] for row in rows
        }

        if len(restaurant_ids) > 1:
            raise HTTPException(
                status_code=400,
                detail="Please order from one restaurant at a time."
            )

        if not rows[0]["is_open"]:
            raise HTTPException(
                status_code=400,
                detail="Restaurant is currently closed."
            )

        items = []
        total = 0
        preparation_times = []

        for row in rows:
            error = check_food_safety(row, profile)

            if error:
                raise HTTPException(
                    status_code=400,
                    detail=f"{row['dish_name']}: {error}"
                )

            subtotal = row["price"] * row["quantity"]
            total += subtotal

            if row["prep_minutes"] is not None:
                preparation_times.append(row["prep_minutes"])

            items.append({
                "dish_id": row["dish_id"],
                "name": row["dish_name"],
                "quantity": row["quantity"],
                "unit_price": round(row["price"], 2),
                "subtotal": round(subtotal, 2)
            })

        prep_minutes = (
            max(preparation_times)
            if preparation_times else None
        )

        return {
            "status": "PREVIEW",
            "user_id": authenticated_user_id,
            "restaurant": rows[0]["restaurant_name"],
            "city": rows[0]["restaurant_city"],
            "items": items,
            "total_items": sum(
                item["quantity"] for item in items
            ),
            "subtotal": round(total, 2),
            "total": round(total, 2),
            "estimated_preparation_minutes": prep_minutes,
            "delivery_eta": None,
            "high_value_confirmation_required": total > 2000,
            "message": (
                "Order exceeds Rs. 2000. Explicit confirmation is required."
                if total > 2000
                else "Please review your order before confirming."
            )
        }

    finally:
        conn.close()
