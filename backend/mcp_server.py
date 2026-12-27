
import traceback
import sqlite3
import json
import hashlib
import uuid
import time

from pathlib import Path
from pydantic import AnyHttpUrl

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"
RESOURCE_URL = "http://127.0.0.1:8001/mcp"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def prepare_mcp_tables():
    conn = get_db()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS order_confirmations (
                confirmation_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                restaurant_id TEXT NOT NULL,
                items TEXT NOT NULL,
                total REAL NOT NULL,
                expires_at INTEGER NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------
# AUTHENTICATION
# --------------------------------------------------

class TwiggyTokenVerifier(TokenVerifier):

    async def verify_token(self, token: str) -> AccessToken | None:

        token_hash = hashlib.sha256(token.encode()).hexdigest()
        conn = get_db()

        try:
            user = conn.execute(
                """
                SELECT user_id
                FROM eval_tokens
                WHERE token_hash = ?
                """,
                (token_hash,)
            ).fetchone()
        finally:
            conn.close()

        if not user:
            return None

        user_id = user["user_id"]

        return AccessToken(
            token=token,
            client_id=user_id,
            subject=user_id,
            scopes=["twiggy"]
        )


mcp = MCPServer(
    "Twiggy Genie",
    token_verifier=TwiggyTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl("https://twiggy-genie.local"),
        resource_server_url=AnyHttpUrl(RESOURCE_URL),
        required_scopes=["twiggy"],
        validate_token_resource=False
    )
)


def current_user_id():

    access_token = get_access_token()

    if access_token is None:
        raise PermissionError("Authentication required")

    return access_token.subject or access_token.client_id


# --------------------------------------------------
# FOOD SAFETY
# --------------------------------------------------

def check_dish_safety(dish, profile):

    diet = str(profile["diet"]).strip().lower()
    veg_type = str(dish["veg_type"]).strip().lower()

    if diet == "veg":
        if veg_type != "veg":
            return False, "Only vegetarian dishes are allowed"

    elif diet == "jain":
        if veg_type != "veg":
            return False, "Jain profile requires vegetarian dishes"

        if not dish["jain_friendly"]:
            return False, "This dish is not Jain-friendly"

    elif diet == "eggetarian":
        if veg_type == "nonveg":
            return False, "Non-vegetarian dishes are not allowed"

    elif diet != "nonveg":
        return False, "Unknown dietary preference"

    dish_allergens = json.loads(dish["allergens"] or "[]")
    user_allergens = json.loads(profile["allergens"] or "[]")

    def normalize_allergen(item):
        item = str(item).strip().lower()

        aliases = {
            "peanuts": "peanut",
            "tree nuts": "tree_nut",
            "tree nut": "tree_nut",
            "tree_nuts": "tree_nut"
        }

        return aliases.get(item, item)

    dish_allergens = {
        normalize_allergen(item) for item in dish_allergens
    }

    user_allergens = {
        normalize_allergen(item) for item in user_allergens
    }

    common = dish_allergens.intersection(user_allergens)

    if common:
        return False, "Allergen warning: " + ", ".join(sorted(common))

    return True, "Safe"


def get_profile(conn, user_id):

    profile = conn.execute(
        "SELECT * FROM profiles WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if not profile:
        raise ValueError("User profile not found")

    return profile


# --------------------------------------------------
# TOOL 1: SEARCH RESTAURANTS
# --------------------------------------------------

@mcp.tool()
def search_restaurants(
    city: str,
    cuisine: str = "",
    veg_only: bool = False,
    min_rating: float = 0,
    max_price_band: int = 4
) -> dict:

    """Search open restaurants by city, cuisine, rating and price."""

    conn = get_db()

    try:
        query = """
            SELECT *
            FROM restaurants
            WHERE LOWER(city) = LOWER(?)
            AND is_open = 1
            AND COALESCE(rating, 0) >= ?
            AND COALESCE(price_band, 4) <= ?
        """

        params = [city, min_rating, max_price_band]

        if cuisine:
            query += " AND LOWER(cuisine) LIKE LOWER(?)"
            params.append(f"%{cuisine}%")

        if veg_only:
            query += """
                AND EXISTS (
                    SELECT 1 FROM dishes
                    WHERE dishes.restaurant_id = restaurants.id
                    AND LOWER(dishes.veg_type) = 'veg'
                )
            """

        query += " ORDER BY rating DESC LIMIT 20"

        rows = conn.execute(query, params).fetchall()

        return {
            "count": len(rows),
            "restaurants": [dict(row) for row in rows]
        }

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 2: GET MENU
# --------------------------------------------------

@mcp.tool()
def get_menu(restaurant_id: str) -> dict:

    """Get all dishes and prices for a restaurant."""

    conn = get_db()

    try:
        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id,)
        ).fetchone()

        if not restaurant:
            raise ValueError("Restaurant not found")

        dishes = conn.execute(
            """
            SELECT *
            FROM dishes
            WHERE restaurant_id = ?
            ORDER BY name
            """,
            (restaurant_id,)
        ).fetchall()

        return {
            "restaurant": dict(restaurant),
            "dishes": [
                {
                    **dict(dish),
                    "allergens": json.loads(dish["allergens"] or "[]")
                }
                for dish in dishes
            ]
        }

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 3: ADD TO CART
# --------------------------------------------------

@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict:

    """Add a food item to the authenticated user's cart."""

    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20")

    user_id = current_user_id()
    conn = get_db()

    try:
        profile = get_profile(conn, user_id)

        dish = conn.execute(
            "SELECT * FROM dishes WHERE id = ?",
            (dish_id,)
        ).fetchone()

        if not dish:
            raise ValueError("Dish not found")

        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (dish["restaurant_id"],)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed")

        safe, reason = check_dish_safety(dish, profile)

        if not safe:
            raise ValueError(reason)

        conn.execute(
            "INSERT OR IGNORE INTO carts (user_id) VALUES (?)",
            (user_id,)
        )

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        existing = conn.execute(
            """
            SELECT dishes.restaurant_id
            FROM cart_items
            JOIN dishes ON dishes.id = cart_items.dish_id
            WHERE cart_items.cart_id = ?
            LIMIT 1
            """,
            (cart["id"],)
        ).fetchone()

        if existing and existing["restaurant_id"] != dish["restaurant_id"]:
            raise ValueError(
                "Your cart contains dishes from another restaurant. "
                "Clear the cart before switching restaurants."
            )

        conn.execute(
            """
            INSERT INTO cart_items (cart_id, dish_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(cart_id, dish_id)
            DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (cart["id"], dish_id, quantity)
        )

        conn.commit()

        return {
            "message": "Item added successfully",
            "dish": dish["name"],
            "quantity_added": quantity
        }

    except Exception:
        print("\n========== ADD TO CART BACKEND ERROR ==========")
        traceback.print_exc()
        print("===============================================\n")
        raise

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 4: VIEW CART
# --------------------------------------------------

@mcp.tool()
def view_cart() -> dict:

    """View the authenticated user's cart and total."""

    user_id = current_user_id()
    conn = get_db()

    try:
        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if not cart:
            return {"items": [], "total": 0}

        rows = conn.execute(
            """
            SELECT
                dishes.id,
                dishes.name,
                dishes.price,
                cart_items.quantity,
                restaurants.name AS restaurant_name,
                cart_items.quantity * dishes.price AS subtotal
            FROM cart_items
            JOIN dishes ON dishes.id = cart_items.dish_id
            JOIN restaurants ON restaurants.id = dishes.restaurant_id
            WHERE cart_items.cart_id = ?
            """,
            (cart["id"],)
        ).fetchall()

        items = [dict(row) for row in rows]
        total = sum(item["subtotal"] for item in items)

        return {
            "items": items,
            "total": round(total, 2)
        }

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 5: CLEAR CART
# --------------------------------------------------

@mcp.tool()
def clear_cart() -> dict:

    """Remove all items from the authenticated user's cart."""

    user_id = current_user_id()
    conn = get_db()

    try:
        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if not cart:
            return {
                "message": "Your cart is already empty",
                "items_removed": 0
            }

        cursor = conn.execute(
            "DELETE FROM cart_items WHERE cart_id = ?",
            (cart["id"],)
        )

        conn.commit()

        return {
            "message": "Cart cleared successfully",
            "items_removed": cursor.rowcount
        }

    except Exception:
        print("\n========== CLEAR CART BACKEND ERROR ==========")
        traceback.print_exc()
        print("==============================================\n")
        raise

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 6: PREVIEW ORDER
# --------------------------------------------------

@mcp.tool()
def preview_order() -> dict:

    """Preview the cart and create a confirmation ID."""

    user_id = current_user_id()
    conn = get_db()

    try:
        profile = get_profile(conn, user_id)

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if not cart:
            raise ValueError("Your cart is empty")

        rows = conn.execute(
            """
            SELECT
                dishes.id AS dish_id,
                dishes.name,
                dishes.price,
                dishes.veg_type,
                dishes.jain_friendly,
                dishes.allergens,
                cart_items.quantity,
                dishes.restaurant_id
            FROM cart_items
            JOIN dishes ON dishes.id = cart_items.dish_id
            WHERE cart_items.cart_id = ?
            """,
            (cart["id"],)
        ).fetchall()

        if not rows:
            raise ValueError("Your cart is empty")

        restaurant_id = rows[0]["restaurant_id"]

        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id,)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed")

        items = []

        for row in rows:

            if row["restaurant_id"] != restaurant_id:
                raise ValueError("Cart must contain one restaurant only")

            safe, reason = check_dish_safety(row, profile)

            if not safe:
                raise ValueError(reason)

            items.append({
                "dish_id": row["dish_id"],
                "name": row["name"],
                "quantity": row["quantity"],
                "price": row["price"]
            })

        total = sum(
            item["price"] * item["quantity"]
            for item in items
        )

        if total > profile["budget"]:
            raise ValueError("Order exceeds your profile budget")

        if total > 2000:
            raise ValueError(
                "Order exceeds ₹2,000. Additional confirmation is required."
            )

        confirmation_id = str(uuid.uuid4())
        expires_at = int(time.time()) + 600

        conn.execute(
            """
            INSERT INTO order_confirmations
            (confirmation_id, user_id, restaurant_id,
             items, total, expires_at, used)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (
                confirmation_id,
                user_id,
                restaurant_id,
                json.dumps(items),
                total,
                expires_at
            )
        )

        conn.commit()

        return {
            "restaurant": restaurant["name"],
            "items": items,
            "total": round(total, 2),
            "confirmation_id": confirmation_id,
            "expires_in_seconds": 600,
            "message": "Ask the user for explicit approval before placing the order."
        }

    except Exception:
        print("\n========== PREVIEW ORDER BACKEND ERROR ==========")
        traceback.print_exc()
        print("==================================================\n")
        raise

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 7: PLACE ORDER
# --------------------------------------------------

@mcp.tool()
def place_order(confirmation_id: str) -> dict:

    """Place an order only with a valid, unused confirmation ID."""

    user_id = current_user_id()
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        confirmation = conn.execute(
            """
            SELECT *
            FROM order_confirmations
            WHERE confirmation_id = ?
            AND user_id = ?
            AND used = 0
            """,
            (confirmation_id, user_id)
        ).fetchone()

        if not confirmation:
            raise ValueError("Invalid or already used confirmation ID")

        if int(time.time()) > confirmation["expires_at"]:
            raise ValueError("Confirmation ID has expired")

        restaurant = conn.execute(
            "SELECT is_open FROM restaurants WHERE id = ?",
            (confirmation["restaurant_id"],)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed")

        items = json.loads(confirmation["items"])
        profile = get_profile(conn, user_id)

        for item in items:
            dish = conn.execute(
                "SELECT * FROM dishes WHERE id = ?",
                (item["dish_id"],)
            ).fetchone()

            if not dish:
                raise ValueError("A dish is no longer available")

            safe, reason = check_dish_safety(dish, profile)

            if not safe:
                raise ValueError(reason)

        cursor = conn.execute(
            """
            INSERT INTO orders
            (user_id, restaurant_id, items, total, status)
            VALUES (?, ?, ?, ?, 'PLACED')
            """,
            (
                user_id,
                confirmation["restaurant_id"],
                confirmation["items"],
                confirmation["total"]
            )
        )

        order_id = cursor.lastrowid

        conn.execute(
            "UPDATE order_confirmations SET used = 1 WHERE confirmation_id = ?",
            (confirmation_id,)
        )

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if cart:
            conn.execute(
                "DELETE FROM cart_items WHERE cart_id = ?",
                (cart["id"],)
            )

        conn.commit()

        return {
            "message": "Order placed successfully",
            "order_id": order_id,
            "status": "PLACED",
            "total": confirmation["total"]
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 8: TRACK ORDER
# --------------------------------------------------

@mcp.tool()
def track_order(order_id: int) -> dict:

    """Track an order belonging to the authenticated user."""

    user_id = current_user_id()
    conn = get_db()

    try:
        order = conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user_id)
        ).fetchone()

        if not order:
            raise ValueError("Order not found")

        statuses = [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED"
        ]

        current = order["status"]

        if current in statuses and current != "DELIVERED":
            next_status = statuses[statuses.index(current) + 1]

            conn.execute(
                "UPDATE orders SET status = ? WHERE id = ? AND user_id = ?",
                (next_status, order_id, user_id)
            )

            conn.commit()
            current = next_status

        return {
            "order_id": order_id,
            "status": current,
            "total": order["total"]
        }

    finally:
        conn.close()


# --------------------------------------------------
# TOOL 9: CANCEL ORDER
# --------------------------------------------------

@mcp.tool()
def cancel_order(order_id: int) -> dict:

    """Cancel an order if it has not progressed beyond ACCEPTED."""

    user_id = current_user_id()
    conn = get_db()

    try:
        order = conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user_id)
        ).fetchone()

        if not order:
            raise ValueError("Order not found")

        if order["status"] not in ["PLACED", "ACCEPTED"]:
            raise ValueError("This order can no longer be cancelled")

        conn.execute(
            """
            UPDATE orders
            SET status = 'CANCELLED'
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user_id)
        )

        conn.commit()

        return {
            "order_id": order_id,
            "status": "CANCELLED",
            "message": "Order cancelled successfully"
        }

    finally:
        conn.close()


# --------------------------------------------------
# START MCP SERVER
# --------------------------------------------------

if __name__ == "__main__":

    prepare_mcp_tables()

    print("Starting Twiggy Genie MCP server on port 8001...")

    mcp.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=8001,
        json_response=True
    )
