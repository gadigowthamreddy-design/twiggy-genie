
import sqlite3
import json
import uuid
import time
import os
import hashlib
import traceback

from pathlib import Path
from pydantic import AnyHttpUrl

from database import initialize_database

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token


# ==================================================
# DATABASE CONFIGURATION
# ==================================================

DB_PATH = Path(__file__).resolve().parent / "twiggy.db"

RESOURCE_URL = os.getenv(
    "MCP_RESOURCE_URL",
    "http://127.0.0.1:8001/mcp"
)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn



def prepare_mcp_tables():
    initialize_database()

    conn = get_db()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS eval_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS order_confirmations (
                confirmation_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                restaurant_id TEXT,
                items TEXT,
                total REAL,
                expires_at REAL NOT NULL,
                used INTEGER DEFAULT 0
            )
        """)

        # Register evaluation token securely from environment variables
        eval_token = os.getenv("EVAL_TOKEN")
        eval_user_id = os.getenv("EVAL_USER_ID")

        if eval_token and eval_user_id:
            token_hash = hashlib.sha256(
                eval_token.strip().encode("utf-8")
            ).hexdigest()

            conn.execute("""
                INSERT OR REPLACE INTO eval_tokens
                (token_hash, user_id)
                VALUES (?, ?)
            """, (
                token_hash,
                eval_user_id.strip()
            ))

            print("Evaluation token registered successfully.")

        else:
            print(
                "WARNING: EVAL_TOKEN or EVAL_USER_ID is missing."
            )

        conn.commit()

    except Exception:
        conn.rollback()
        traceback.print_exc()
        raise

    finally:
        conn.close()

# ==================================================
# AUTHENTICATION
# ==================================================

class TwiggyTokenVerifier(TokenVerifier):

    async def verify_token(self, token: str) -> AccessToken | None:

        if not token:
            print("AUTH ERROR: Empty token received.", flush=True)
            return None

        token = token.strip()

        token_hash = hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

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

        except sqlite3.Error:
            print("AUTH ERROR: Database lookup failed.", flush=True)
            traceback.print_exc()
            return None

        finally:
            conn.close()

        if not user:
            print(
                "AUTH ERROR: Token hash not found in database.",
                flush=True
            )
            return None

        print("AUTH SUCCESS: Evaluation token verified.", flush=True)

        return AccessToken(
            token=token,
            client_id=user["user_id"],
            subject=user["user_id"],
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
        raise PermissionError("Authentication required.")

    user_id = access_token.subject or access_token.client_id

    if not user_id:
        raise PermissionError("Invalid user authentication.")

    return user_id


# ==================================================
# ALLERGEN NORMALIZATION
# ==================================================

def normalize_allergen(item):

    item = str(item).strip().lower()

    aliases = {
        "peanuts": "peanut",
        "groundnuts": "peanut",
        "tree nuts": "tree_nut",
        "tree nut": "tree_nut",
        "tree_nuts": "tree_nut",
        "milk products": "milk"
    }

    return aliases.get(item, item)


def parse_allergens(value):

    if not value:
        return []

    if isinstance(value, list):
        return [
            normalize_allergen(item)
            for item in value
            if str(item).strip()
        ]

    try:
        parsed = json.loads(value)

        if isinstance(parsed, list):
            return [
                normalize_allergen(item)
                for item in parsed
                if str(item).strip()
            ]

    except (TypeError, json.JSONDecodeError):
        pass

    return [
        normalize_allergen(item)
        for item in str(value).split(",")
        if item.strip()
    ]


# ==================================================
# FOOD SAFETY
# ==================================================

def check_dish_safety(dish, profile):

    diet = str(profile["diet"]).strip().lower()
    veg_type = str(dish["veg_type"]).strip().lower()

    if diet == "veg":
        if veg_type != "veg":
            return False, "Only vegetarian dishes are allowed."

    elif diet == "jain":

        if veg_type != "veg":
            return False, "Jain profile requires vegetarian dishes."

        if not dish["jain_friendly"]:
            return False, "This dish is not Jain-friendly."

    elif diet == "eggetarian":

        if veg_type == "nonveg":
            return False, "Non-vegetarian dishes are not allowed."

    elif diet != "nonveg":
        return False, "Unknown dietary preference."

    dish_allergens = set(parse_allergens(dish["allergens"]))
    user_allergens = set(parse_allergens(profile["allergens"]))

    common = dish_allergens.intersection(user_allergens)

    if common:
        return False, "Allergen warning: " + ", ".join(sorted(common))

    return True, "Safe"


# ==================================================
# GET USER PROFILE
# ==================================================

def get_profile(conn, user_id):

    profile = conn.execute(
        "SELECT * FROM profiles WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if not profile:
        raise ValueError(
            "User profile not found. Please save your food profile first."
        )

    return profile


# ==================================================
# SAVE USER PROFILE
# ==================================================

@mcp.tool()
def save_profile(
    name: str,
    address: str,
    city: str,
    diet: str = "veg",
    allergens: str = "",
    budget: float = 500
) -> dict:

    """Save the authenticated user's food profile."""

    user_id = current_user_id()

    name = name.strip()
    address = address.strip()
    city = city.strip()
    diet = diet.strip().lower()

    if not name or not address or not city:
        raise ValueError("Name, address and city are required.")

    if diet not in ["veg", "nonveg", "jain", "eggetarian"]:
        raise ValueError("Invalid dietary preference.")

    if budget <= 0:
        raise ValueError("Budget must be greater than zero.")

    allergen_list = parse_allergens(allergens)

    conn = get_db()

    try:
        conn.execute(
            """
            INSERT INTO profiles (
                user_id, name, address, city, diet, allergens, budget
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id)
            DO UPDATE SET
                name = excluded.name,
                address = excluded.address,
                city = excluded.city,
                diet = excluded.diet,
                allergens = excluded.allergens,
                budget = excluded.budget
            """,
            (
                user_id,
                name,
                address,
                city,
                diet,
                json.dumps(allergen_list),
                float(budget)
            )
        )

        conn.commit()

        return {
            "message": "Profile saved successfully",
            "name": name,
            "city": city,
            "diet": diet,
            "budget": float(budget)
        }

    except Exception:
        conn.rollback()
        traceback.print_exc()
        raise

    finally:
        conn.close()


# ==================================================
# TOOL 1: SEARCH RESTAURANTS
# ==================================================

@mcp.tool()
def search_restaurants(
    city: str,
    cuisine: str = "",
    veg_only: bool = False,
    min_rating: float = 0,
    max_price_band: int = 4
) -> dict:

    """Search restaurants by city, cuisine, rating and price band."""

    if not city.strip():
        raise ValueError("City is required.")

    if not 0 <= min_rating <= 5:
        raise ValueError("Rating must be between 0 and 5.")

    if not 1 <= max_price_band <= 4:
        raise ValueError("Price band must be between 1 and 4.")

    conn = get_db()

    try:
        query = """
            SELECT *
            FROM restaurants
            WHERE LOWER(city) = LOWER(?)
            AND is_open = 1
            AND COALESCE(rating, 0) >= ?
            AND CAST(COALESCE(price_band, '4') AS INTEGER) <= ?
        """

        params = [city.strip(), min_rating, max_price_band]

        if cuisine.strip():
            query += " AND LOWER(cuisine) LIKE LOWER(?)"
            params.append(f"%{cuisine.strip()}%")

        if veg_only:
            query += """
                AND EXISTS (
                    SELECT 1
                    FROM dishes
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


# ==================================================
# TOOL 2: GET MENU
# ==================================================

@mcp.tool()
def get_menu(restaurant_id: str) -> dict:

    """Get all dishes and prices for a restaurant."""

    restaurant_id = str(restaurant_id).strip()

    conn = get_db()

    try:
        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id,)
        ).fetchone()

        if not restaurant:
            raise ValueError("Restaurant not found.")

        dishes = conn.execute(
            """
            SELECT *
            FROM dishes
            WHERE restaurant_id = ?
            ORDER BY name
            """,
            (restaurant_id,)
        ).fetchall()

        result = []

        for dish in dishes:
            item = dict(dish)
            item["allergens"] = parse_allergens(item.get("allergens"))
            result.append(item)

        return {
            "restaurant": dict(restaurant),
            "dishes": result
        }

    finally:
        conn.close()


# ==================================================
# TOOL 3: ADD TO CART
# ==================================================

@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1
) -> dict:

    """Add a dish to the authenticated user's cart."""

    dish_id = str(dish_id).strip()

    if not dish_id:
        raise ValueError("Dish ID is required.")

    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20.")

    user_id = current_user_id()
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        profile = get_profile(conn, user_id)

        dish = conn.execute(
            "SELECT * FROM dishes WHERE id = ?",
            (dish_id,)
        ).fetchone()

        if not dish:
            raise ValueError("Dish not found.")

        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (dish["restaurant_id"],)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed.")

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

        other_restaurant = conn.execute(
            """
            SELECT dishes.restaurant_id
            FROM cart_items
            JOIN dishes ON dishes.id = cart_items.dish_id
            WHERE cart_items.cart_id = ?
            LIMIT 1
            """,
            (cart["id"],)
        ).fetchone()

        if (
            other_restaurant
            and other_restaurant["restaurant_id"] != dish["restaurant_id"]
        ):
            raise ValueError(
                "Your cart contains dishes from another restaurant. "
                "Clear your cart before switching restaurants."
            )

        existing = conn.execute(
            """
            SELECT quantity FROM cart_items
            WHERE cart_id = ? AND dish_id = ?
            """,
            (cart["id"], dish_id)
        ).fetchone()

        if existing and existing["quantity"] + quantity > 20:
            raise ValueError("Maximum total quantity for one dish is 20.")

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
            "dish_id": dish_id,
            "quantity_added": quantity
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==================================================
# TOOL 4: VIEW CART
# ==================================================

@mcp.tool()
def view_cart() -> dict:

    """View the authenticated user's cart."""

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
                dishes.id AS dish_id,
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
        total = sum(float(item["subtotal"]) for item in items)

        return {
            "items": items,
            "total": round(total, 2)
        }

    finally:
        conn.close()


# ==================================================
# TOOL 5: CLEAR CART
# ==================================================

@mcp.tool()
def clear_cart() -> dict:

    """Clear the authenticated user's cart."""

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
        conn.rollback()
        raise

    finally:
        conn.close()


# ==================================================
# TOOL 6: PREVIEW ORDER
# ==================================================

@mcp.tool()
def preview_order() -> dict:

    """Preview the cart and create an order confirmation ID."""

    user_id = current_user_id()
    conn = get_db()

    try:
        profile = get_profile(conn, user_id)

        cart = conn.execute(
            "SELECT id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if not cart:
            raise ValueError("Your cart is empty.")

        rows = conn.execute(
            """
            SELECT
                dishes.id AS dish_id,
                dishes.name,
                dishes.price,
                dishes.veg_type,
                dishes.jain_friendly,
                dishes.allergens,
                dishes.prep_minutes,
                cart_items.quantity,
                dishes.restaurant_id
            FROM cart_items
            JOIN dishes ON dishes.id = cart_items.dish_id
            WHERE cart_items.cart_id = ?
            """,
            (cart["id"],)
        ).fetchall()

        if not rows:
            raise ValueError("Your cart is empty.")

        restaurant_id = rows[0]["restaurant_id"]

        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id,)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed.")

        items = []
        prep_minutes = 0

        for row in rows:

            if row["restaurant_id"] != restaurant_id:
                raise ValueError("Cart must contain one restaurant only.")

            safe, reason = check_dish_safety(row, profile)

            if not safe:
                raise ValueError(reason)

            items.append({
                "dish_id": row["dish_id"],
                "name": row["name"],
                "quantity": row["quantity"],
                "price": row["price"],
                "subtotal": round(
                    float(row["price"]) * row["quantity"], 2
                )
            })

            prep_minutes = max(
                prep_minutes,
                row["prep_minutes"] or 0
            )

        total = sum(item["subtotal"] for item in items)

        if total > float(profile["budget"]):
            raise ValueError("Order exceeds your profile budget.")

        confirmation_id = str(uuid.uuid4())
        expires_at = int(time.time()) + 600

        conn.execute(
            """
            INSERT INTO order_confirmations (
                confirmation_id,
                user_id,
                restaurant_id,
                items,
                total,
                expires_at,
                used
            )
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
            "prep_minutes": prep_minutes,
            "high_value_confirmation_required": total > 2000,
            "message": (
                "Order exceeds Rs. 2000. Obtain explicit user approval."
                if total > 2000
                else "Review the order and ask the user for approval."
            )
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==================================================
# TOOL 7: PLACE ORDER
# ==================================================

@mcp.tool()
def place_order(confirmation_id: str) -> dict:

    """Place an order using a valid, unused confirmation ID."""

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
            raise ValueError("Invalid or already used confirmation ID.")

        if time.time() > confirmation["expires_at"]:
            raise ValueError("Confirmation ID has expired.")

        if (
            confirmation["restaurant_id"] is None
            or confirmation["items"] is None
            or confirmation["total"] is None
        ):
            raise ValueError("Confirmation data is incomplete.")

        restaurant = conn.execute(
            "SELECT is_open FROM restaurants WHERE id = ?",
            (confirmation["restaurant_id"],)
        ).fetchone()

        if not restaurant or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed.")

        items = json.loads(confirmation["items"])

        if not items:
            raise ValueError("Order contains no items.")

        profile = get_profile(conn, user_id)

        current_items = []
        total = 0

        for item in items:

            dish = conn.execute(
                "SELECT * FROM dishes WHERE id = ?",
                (str(item["dish_id"]),)
            ).fetchone()

            if not dish:
                raise ValueError("A dish is no longer available.")

            safe, reason = check_dish_safety(dish, profile)

            if not safe:
                raise ValueError(reason)

            if dish["restaurant_id"] != confirmation["restaurant_id"]:
                raise ValueError("Invalid restaurant in order.")

            subtotal = float(dish["price"]) * int(item["quantity"])
            total += subtotal

            current_items.append({
                "dish_id": dish["id"],
                "name": dish["name"],
                "quantity": int(item["quantity"]),
                "price": dish["price"],
                "subtotal": round(subtotal, 2)
            })

        if abs(total - float(confirmation["total"])) > 0.01:
            raise ValueError(
                "Order price changed. Please preview your cart again."
            )

        if total > float(profile["budget"]):
            raise ValueError("Order exceeds your profile budget.")

        cursor = conn.execute(
            """
            INSERT INTO orders (
                user_id,
                restaurant_id,
                items,
                total,
                status
            )
            VALUES (?, ?, ?, ?, 'PLACED')
            """,
            (
                user_id,
                confirmation["restaurant_id"],
                json.dumps(current_items),
                round(total, 2)
            )
        )

        order_id = cursor.lastrowid

        conn.execute(
            """
            UPDATE order_confirmations
            SET used = 1
            WHERE confirmation_id = ?
            """,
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
            "total": round(total, 2),
            "items": current_items
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==================================================
# TOOL 8: TRACK ORDER
# ==================================================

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
            raise ValueError("Order not found.")

        result = dict(order)

        try:
            result["items"] = json.loads(result["items"] or "[]")
        except (TypeError, json.JSONDecodeError):
            result["items"] = []

        return result

    finally:
        conn.close()


# ==================================================
# TOOL 9: CANCEL ORDER
# ==================================================

@mcp.tool()
def cancel_order(order_id: int) -> dict:

    """Cancel an order if its status is PLACED or ACCEPTED."""

    user_id = current_user_id()
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        order = conn.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user_id)
        ).fetchone()

        if not order:
            raise ValueError("Order not found.")

        if order["status"] not in ["PLACED", "ACCEPTED"]:
            raise ValueError(
                "This order can no longer be cancelled."
            )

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

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()



# ==================================================
# START MCP SERVER
# ==================================================

if __name__ == "__main__":

    print(
        "Initializing Twiggy Genie database...",
        flush=True
    )

    # Create database tables and register evaluation token
    prepare_mcp_tables()

    print(
        "Starting Twiggy Genie MCP server on port 8001...",
        flush=True
    )

    # Start MCP server
    mcp.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=8001,
        json_response=True
    )
