
import sqlite3
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from auth import get_current_user
from cart import check_food_safety


router = APIRouter(prefix="/orders", tags=["Orders"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


class PlaceOrderRequest(BaseModel):
    user_id: str
    confirmed: bool = False


def verify_user(requested_user_id, authenticated_user_id):
    if requested_user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only access your own orders."
        )


@router.post("/place")
def place_order(
    request: PlaceOrderRequest,
    authenticated_user_id: str = Depends(get_current_user)
):
    verify_user(request.user_id, authenticated_user_id)

    if not request.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Please confirm your order before placing it."
        )

    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        profile = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (authenticated_user_id,)
        ).fetchone()

        if not profile:
            raise HTTPException(
                status_code=404,
                detail="Please create your food profile first."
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

        items = conn.execute(
            """
            SELECT
                ci.dish_id,
                ci.quantity,
                d.name,
                d.price,
                d.restaurant_id,
                d.veg_type,
                d.jain_friendly,
                d.allergens,
                r.name AS restaurant_name,
                r.is_open
            FROM cart_items ci
            JOIN dishes d ON d.id = ci.dish_id
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE ci.cart_id = ?
            """,
            (cart["id"],)
        ).fetchall()

        if not items:
            raise HTTPException(
                status_code=400,
                detail="Your cart is empty."
            )

        restaurant_ids = {
            item["restaurant_id"] for item in items
        }

        if len(restaurant_ids) != 1:
            raise HTTPException(
                status_code=400,
                detail="Please order from one restaurant at a time."
            )

        if not items[0]["is_open"]:
            raise HTTPException(
                status_code=400,
                detail="Restaurant is currently closed."
            )

        total = 0
        order_items = []

        for dish in items:
            safe, message = check_food_safety(profile, dish)

            if not safe:
                raise HTTPException(
                    status_code=400,
                    detail=f"{dish['name']}: {message}"
                )

            subtotal = float(dish["price"]) * dish["quantity"]
            total += subtotal

            order_items.append({
                "dish_id": dish["dish_id"],
                "name": dish["name"],
                "quantity": dish["quantity"],
                "price": dish["price"],
                "subtotal": round(subtotal, 2)
            })

        total = round(total, 2)

        if total > float(profile["budget"]):
            raise HTTPException(
                status_code=400,
                detail="Order total exceeds your saved food budget."
            )

        cursor = conn.execute(
            """
            INSERT INTO orders
            (user_id, restaurant_id, items, total, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                authenticated_user_id,
                items[0]["restaurant_id"],
                json.dumps(order_items),
                total,
                "PLACED"
            )
        )

        order_id = cursor.lastrowid

        conn.execute(
            "DELETE FROM cart_items WHERE cart_id = ?",
            (cart["id"],)
        )

        conn.commit()

        return {
            "message": "Order placed successfully.",
            "order_id": order_id,
            "status": "PLACED",
            "total": total,
            "items": order_items
        }

    except HTTPException:
        conn.rollback()
        raise

    except sqlite3.Error as error:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to place your order."
        ) from error

    finally:
        conn.close()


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

        try:
            result["items"] = json.loads(
                result["items"] or "[]"
            )
        except (json.JSONDecodeError, TypeError):
            result["items"] = []

        return result

    except HTTPException:
        raise

    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve order."
        ) from error

    finally:
        conn.close()
