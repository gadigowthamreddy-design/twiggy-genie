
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

router = APIRouter(prefix="/orders", tags=["Orders"])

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
            detail="You cannot access another user's orders."
        )


# REQUEST MODEL
class PlaceOrderRequest(BaseModel):
    user_id: str = Field(min_length=1)
    confirmed: bool = False


# PLACE ORDER
@router.post("/place")
def place_order(
    request: PlaceOrderRequest,
    authenticated_user_id: str = Depends(get_current_user)
):

    verify_user(request.user_id, authenticated_user_id)

    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Please explicitly confirm your order."
        )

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
                d.name,
                d.veg_type,
                d.jain_friendly,
                d.allergens,
                d.price,
                d.prep_minutes,
                d.restaurant_id,
                r.name AS restaurant_name,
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

        from cart import check_food_safety

        items = []
        total = 0

        for row in rows:
            error = check_food_safety(row, profile)

            if error:
                raise HTTPException(
                    status_code=400,
                    detail=f"{row['name']}: {error}"
                )

            subtotal = row["price"] * row["quantity"]
            total += subtotal

            items.append({
                "dish_id": row["dish_id"],
                "name": row["name"],
                "quantity": row["quantity"],
                "price": row["price"],
                "subtotal": subtotal
            })

        # High-value order confirmation
        if total > 2000 and not request.confirmed:
            raise HTTPException(
                status_code=400,
                detail="Explicit confirmation required for orders above Rs. 2000."
            )

        cursor = conn.execute("""
            INSERT INTO orders
            (user_id, restaurant_id, items, total, status)
            VALUES (?, ?, ?, ?, ?)
        """, (
            authenticated_user_id,
            rows[0]["restaurant_id"],
            json.dumps(items),
            total,
            "PLACED"
        ))

        order_id = cursor.lastrowid

        # Clear cart after successful order
        conn.execute(
            "DELETE FROM cart_items WHERE cart_id = ?",
            (cart["id"],)
        )

        conn.commit()

        return {
            "message": "Order placed successfully!",
            "order_id": order_id,
            "restaurant": rows[0]["restaurant_name"],
            "items": items,
            "total": round(total, 2),
            "status": "PLACED"
        }

    finally:
        conn.close()


# TRACK ORDER
@router.get("/{order_id}")
def track_order(
    order_id: int,
    authenticated_user_id: str = Depends(get_current_user)
):

    conn = get_db()

    try:
        order = conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, authenticated_user_id)
        ).fetchone()

        if not order:
            raise HTTPException(
                status_code=404,
                detail="Order not found."
            )

        result = dict(order)
        result["items"] = json.loads(result["items"])

        return result

    finally:
        conn.close()
