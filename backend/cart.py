
import sqlite3
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from auth import get_current_user


router = APIRouter(prefix="/cart", tags=["Cart"])

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


class CartItem(BaseModel):
    user_id: str
    dish_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class PreviewRequest(BaseModel):
    user_id: str


def verify_user(requested_user_id, authenticated_user_id):
    if requested_user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only access your own cart."
        )


def normalize_allergen(allergen):
    value = str(allergen).strip().lower()

    aliases = {
        "peanuts": "peanut",
        "groundnuts": "peanut",
        "tree nuts": "tree nut",
        "milk products": "milk"
    }

    return aliases.get(value, value)


def parse_allergens(value):
    if not value:
        return []

    try:
        parsed = json.loads(value)
        if isinstance(parsed, list):
            return [
                normalize_allergen(item)
                for item in parsed
            ]
    except (json.JSONDecodeError, TypeError):
        pass

    return [
        normalize_allergen(item)
        for item in str(value).split(",")
        if item.strip()
    ]


def check_food_safety(profile, dish):
    diet = str(profile["diet"]).strip().lower()
    dish_type = str(dish["veg_type"] or "").strip().lower()

    if diet == "veg":
        if dish_type not in ("veg", "vegetarian"):
            return False, "This dish is not suitable for a vegetarian."

    elif diet == "jain":
        if not bool(dish["jain_friendly"]):
            return False, "This dish is not marked as Jain-friendly."

    elif diet == "eggetarian":
        if dish_type not in (
            "veg", "vegetarian", "egg", "eggetarian"
        ):
            return False, "This dish is not suitable for an eggetarian."

    elif diet != "nonveg":
        return False, "Invalid diet preference in profile."

    user_allergens = set(parse_allergens(profile["allergens"]))
    dish_allergens = set(parse_allergens(dish["allergens"]))

    conflicts = user_allergens.intersection(dish_allergens)

    if conflicts:
        return False, (
            "Allergen warning: " + ", ".join(sorted(conflicts))
        )

    return True, "Dish is suitable."


@router.post("/add")
def add_to_cart(
    item: CartItem,
    authenticated_user_id: str = Depends(get_current_user)
):
    verify_user(item.user_id, authenticated_user_id)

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

        dish = conn.execute(
            """
            SELECT d.*, r.is_open
            FROM dishes d
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE d.id = ?
            """,
            (item.dish_id,)
        ).fetchone()

        if not dish:
            raise HTTPException(
                status_code=404,
                detail="Dish not found."
            )

        if not dish["is_open"]:
            raise HTTPException(
                status_code=400,
                detail="Restaurant is currently closed."
            )

        safe, message = check_food_safety(profile, dish)

        if not safe:
            raise HTTPException(status_code=400, detail=message)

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

        existing_items = conn.execute(
            """
            SELECT d.restaurant_id
            FROM cart_items ci
            JOIN dishes d ON d.id = ci.dish_id
            WHERE ci.cart_id = ?
            """,
            (cart_id,)
        ).fetchall()

        for existing in existing_items:
            if existing["restaurant_id"] != dish["restaurant_id"]:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Please order from one restaurant at a time. "
                        "Clear your cart first."
                    )
                )

        existing_item = conn.execute(
            """
            SELECT quantity
            FROM cart_items
            WHERE cart_id = ? AND dish_id = ?
            """,
            (cart_id, item.dish_id)
        ).fetchone()

        if existing_item:
            new_quantity = existing_item["quantity"] + item.quantity

            if new_quantity > 20:
                raise HTTPException(
                    status_code=400,
                    detail="Maximum quantity per dish is 20."
                )

            conn.execute(
                """
                UPDATE cart_items
                SET quantity = ?
                WHERE cart_id = ? AND dish_id = ?
                """,
                (new_quantity, cart_id, item.dish_id)
            )
        else:
            conn.execute(
                """
                INSERT INTO cart_items (cart_id, dish_id, quantity)
                VALUES (?, ?, ?)
                """,
                (cart_id, item.dish_id, item.quantity)
            )

        conn.commit()

        return {
            "message": "Item added to cart successfully.",
            "dish_id": item.dish_id,
            "quantity_added": item.quantity
        }

    except HTTPException:
        conn.rollback()
        raise

    except sqlite3.Error as error:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to add item to cart."
        ) from error

    finally:
        conn.close()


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

        items = conn.execute(
            """
            SELECT
                ci.dish_id,
                d.name,
                d.price,
                ci.quantity,
                d.restaurant_id,
                (d.price * ci.quantity) AS subtotal
            FROM cart_items ci
            JOIN dishes d ON d.id = ci.dish_id
            WHERE ci.cart_id = ?
            """,
            (cart["id"],)
        ).fetchall()

        result = [dict(row) for row in items]
        total = sum(float(row["subtotal"]) for row in result)

        return {
            "items": result,
            "total": round(total, 2)
        }

    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve cart."
        ) from error

    finally:
        conn.close()


@router.delete("/{user_id}")
def clear_cart(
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
            return {"message": "Cart is already empty."}

        conn.execute(
            "DELETE FROM cart_items WHERE cart_id = ?",
            (cart["id"],)
        )

        conn.commit()

        return {"message": "Cart cleared successfully."}

    except sqlite3.Error as error:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to clear cart."
        ) from error

    finally:
        conn.close()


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
                d.prep_minutes,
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
            row["restaurant_id"] for row in items
        }

        if len(restaurant_ids) > 1:
            raise HTTPException(
                status_code=400,
                detail="Your cart contains items from multiple restaurants."
            )

        restaurant = items[0]["restaurant_name"]

        if not items[0]["is_open"]:
            raise HTTPException(
                status_code=400,
                detail="Restaurant is currently closed."
            )

        total = 0
        prep_minutes = 0
        result_items = []

        for dish in items:
            safe, message = check_food_safety(profile, dish)

            if not safe:
                raise HTTPException(
                    status_code=400,
                    detail=f"{dish['name']}: {message}"
                )

            subtotal = float(dish["price"]) * dish["quantity"]
            total += subtotal

            if dish["prep_minutes"] is not None:
                prep_minutes = max(
                    prep_minutes,
                    int(dish["prep_minutes"])
                )

            result_items.append({
                "dish_id": dish["dish_id"],
                "name": dish["name"],
                "quantity": dish["quantity"],
                "price": dish["price"],
                "subtotal": round(subtotal, 2)
            })

        if total > float(profile["budget"]):
            raise HTTPException(
                status_code=400,
                detail="Order total exceeds your saved food budget."
            )

        return {
            "restaurant": restaurant,
            "items": result_items,
            "total": round(total, 2),
            "budget": profile["budget"],
            "prep_minutes": prep_minutes,
            "high_value_confirmation_required": total > 2000,
            "message": "Review your order before placing it."
        }

    except HTTPException:
        raise

    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to preview order."
        ) from error

    finally:
        conn.close()
