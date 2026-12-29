
import sqlite3
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def initialize_database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection()

    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS restaurants (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            cuisine TEXT,
            description TEXT,
            lat REAL,
            lng REAL,
            rating REAL,
            open_hours TEXT,
            is_open INTEGER DEFAULT 1,
            price_band INTEGER
        );

        CREATE TABLE IF NOT EXISTS dishes (
            id TEXT PRIMARY KEY,
            restaurant_id TEXT NOT NULL,
            name TEXT NOT NULL,
            veg_type TEXT,
            jain_friendly INTEGER DEFAULT 0,
            spice_level INTEGER,
            allergens TEXT DEFAULT '[]',
            price REAL NOT NULL,
            prep_minutes INTEGER,
            rating REAL,
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id)
        );

        CREATE TABLE IF NOT EXISTS profiles (
            user_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            city TEXT NOT NULL,
            diet TEXT NOT NULL,
            allergens TEXT DEFAULT '[]',
            budget REAL DEFAULT 500
        );

        CREATE TABLE IF NOT EXISTS carts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS cart_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cart_id INTEGER NOT NULL,
            dish_id TEXT NOT NULL,
            quantity INTEGER DEFAULT 1 CHECK(quantity BETWEEN 1 AND 20),
            FOREIGN KEY (cart_id) REFERENCES carts(id),
            FOREIGN KEY (dish_id) REFERENCES dishes(id),
            UNIQUE(cart_id, dish_id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            restaurant_id TEXT NOT NULL,
            items TEXT NOT NULL,
            total REAL NOT NULL,
            status TEXT DEFAULT 'PLACED',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (restaurant_id) REFERENCES restaurants(id)
        );

        CREATE TABLE IF NOT EXISTS order_confirmations (
            confirmation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            restaurant_id TEXT,
            items TEXT,
            total REAL,
            expires_at REAL NOT NULL,
            used INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS eval_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)

        restaurants_file = DATA_DIR / "restaurants.json"
        dishes_file = DATA_DIR / "dishes.json"

        if not restaurants_file.exists():
            raise FileNotFoundError(
                f"Restaurants dataset not found: {restaurants_file}"
            )

        if not dishes_file.exists():
            raise FileNotFoundError(
                f"Dishes dataset not found: {dishes_file}"
            )

        with restaurants_file.open("r", encoding="utf-8") as file:
            restaurants = json.load(file)

        with dishes_file.open("r", encoding="utf-8") as file:
            dishes = json.load(file)

        if not isinstance(restaurants, list):
            raise ValueError("restaurants.json must contain a JSON list.")

        if not isinstance(dishes, list):
            raise ValueError("dishes.json must contain a JSON list.")

        for item in restaurants:
            restaurant_id = str(item["id"])

            conn.execute("""
                INSERT INTO restaurants (
                    id, name, city, cuisine, description,
                    lat, lng, rating, open_hours, is_open, price_band
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    city = excluded.city,
                    cuisine = excluded.cuisine,
                    description = excluded.description,
                    lat = excluded.lat,
                    lng = excluded.lng,
                    rating = excluded.rating,
                    open_hours = excluded.open_hours,
                    is_open = excluded.is_open,
                    price_band = excluded.price_band
            """, (
                restaurant_id,
                item["name"],
                item["city"],
                item.get("cuisine"),
                item.get("description"),
                item.get("lat"),
                item.get("lng"),
                item.get("rating"),
                item.get("open_hours"),
                int(bool(item.get("is_open", True))),
                item.get("price_band")
            ))

        for item in dishes:
            dish_id = str(item["id"])
            restaurant_id = str(item["restaurant_id"])

            allergens = item.get("allergens", [])

            if not isinstance(allergens, str):
                allergens = json.dumps(allergens)

            conn.execute("""
                INSERT INTO dishes (
                    id, restaurant_id, name, veg_type,
                    jain_friendly, spice_level, allergens,
                    price, prep_minutes, rating
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    restaurant_id = excluded.restaurant_id,
                    name = excluded.name,
                    veg_type = excluded.veg_type,
                    jain_friendly = excluded.jain_friendly,
                    spice_level = excluded.spice_level,
                    allergens = excluded.allergens,
                    price = excluded.price,
                    prep_minutes = excluded.prep_minutes,
                    rating = excluded.rating
            """, (
                dish_id,
                restaurant_id,
                item["name"],
                item.get("veg_type", "veg"),
                int(bool(item.get("jain_friendly", False))),
                item.get("spice_level"),
                allergens,
                item["price"],
                item.get("prep_minutes"),
                item.get("rating")
            ))

        conn.commit()

        restaurant_count = conn.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]

        dish_count = conn.execute(
            "SELECT COUNT(*) FROM dishes"
        ).fetchone()[0]

        print("Database initialized successfully.")
        print(f"Restaurants: {restaurant_count}")
        print(f"Dishes: {dish_count}")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    initialize_database()
