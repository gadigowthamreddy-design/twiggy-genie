
import json
import sqlite3
from pathlib import Path

# Project locations
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(__file__).resolve().parent / "twiggy.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database():
    conn = get_connection()
    cursor = conn.cursor()

    # Restaurants table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS restaurants (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            cuisine TEXT NOT NULL,
            description TEXT,
            lat REAL,
            lng REAL,
            rating REAL,
            open_hours TEXT,
            is_open INTEGER NOT NULL,
            price_band INTEGER
        )
    """)

    # ORDERS TABLE
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            restaurant_id TEXT NOT NULL,
            items TEXT NOT NULL,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'PLACED',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Dishes table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dishes (
            id TEXT PRIMARY KEY,
            restaurant_id TEXT NOT NULL,
            name TEXT NOT NULL,
            veg_type TEXT NOT NULL,
            jain_friendly INTEGER NOT NULL,
            spice_level INTEGER,
            allergens TEXT,
            price REAL NOT NULL,
            prep_minutes INTEGER,
            rating REAL,
            FOREIGN KEY (restaurant_id)
                REFERENCES restaurants(id)
        )
    """)



    # User profiles table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS profiles (
            user_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            city TEXT NOT NULL,
            diet TEXT NOT NULL,
            allergens TEXT NOT NULL DEFAULT '[]',
            budget REAL NOT NULL DEFAULT 500
        )
    """)

    # Carts table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS carts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL UNIQUE
        )
    """)

    # Cart items table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cart_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cart_id INTEGER NOT NULL,
            dish_id TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (cart_id) REFERENCES carts(id),
            FOREIGN KEY (dish_id) REFERENCES dishes(id),
            UNIQUE(cart_id, dish_id)
        )
    """)

    conn.commit()

    # Load restaurant data
    with open(DATA_DIR / "restaurants.json", encoding="utf-8") as file:
        restaurants = json.load(file)

    for r in restaurants:
        cursor.execute("""
            INSERT OR REPLACE INTO restaurants
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["id"], r["name"], r["city"], r["cuisine"],
            r["description"], r["lat"], r["lng"],
            r["rating"], r["open_hours"],
            int(r["is_open"]), r["price_band"]
        ))

    # Load dish data
    with open(DATA_DIR / "dishes.json", encoding="utf-8") as file:
        dishes = json.load(file)

    for d in dishes:
        cursor.execute("""
            INSERT OR REPLACE INTO dishes
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            d["id"], d["restaurant_id"], d["name"],
            d["veg_type"], int(d["jain_friendly"]),
            d["spice_level"],
            json.dumps(d["allergens"]),
            d["price"], d["prep_minutes"], d["rating"]
        ))

    conn.commit()

    restaurant_count = cursor.execute(
        "SELECT COUNT(*) FROM restaurants"
    ).fetchone()[0]

    dish_count = cursor.execute(
        "SELECT COUNT(*) FROM dishes"
    ).fetchone()[0]

    conn.close()

    print("Twiggy Genie database created successfully!")
    print("Restaurants:", restaurant_count)
    print("Dishes:", dish_count)


if __name__ == "__main__":
    initialize_database()
