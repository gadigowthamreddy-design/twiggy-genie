# Twiggy Genie – System Architecture

## 1. Overview

Twiggy Genie is a food-ordering backend built using Python and FastAPI. It allows clients to search restaurants, browse menus, manage carts, maintain dietary profiles, and place orders.

MCP integration is planned as the interface for AI assistants.

## 2. Architecture Diagram

```text
             AI Assistant / Client
                      |
                      v
                FastAPI Backend
                      |
        +-------------+-------------+
        |             |             |
        v             v             v
   Restaurant      User Profile    Cart
      APIs             APIs         APIs
        |             |             |
        +-------------+-------------+
                      |
                      v
                 Order APIs
                      |
                      v
                 SQLite Database
                      |
                      v
              Restaurant Dataset
```

## 3. Main Components

### FastAPI Backend
- Provides REST API endpoints.
- Handles incoming requests.
- Connects the application modules.

### Restaurant Module
- Searches restaurants.
- Filters restaurants by city and cuisine.
- Provides restaurant menu information.

### Profile Module
- Stores user information.
- Maintains dietary preferences.
- Stores allergen information and budget.

### Cart Module
- Adds dishes to the cart.
- Displays cart contents.
- Calculates totals.
- Checks dietary restrictions and allergens.

### Order Module
- Creates orders after confirmation.
- Stores order information.
- Provides order tracking by order ID.

### Database Module
- Uses SQLite for data storage.
- Loads restaurant and dish information from JSON datasets.
- Stores profiles, carts, and orders.

## 4. Data Model

Main database tables:

| Table | Purpose |
|---|---|
| restaurants | Restaurant information |
| dishes | Food menu information |
| profiles | User preferences |
| carts | Shopping cart information |
| cart_items | Individual cart dishes |
| orders | Placed orders |

## 5. Food Safety

Before accepting cart items or placing orders, the backend checks:
- Vegetarian and other dietary preferences.
- Jain food restrictions.
- Known allergens.
- Restaurant availability.

The backend rechecks food safety during order placement.

## 6. API Design

Current implemented endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | / | Welcome |
| GET | /health | Health check |
| GET | /restaurants | Search restaurants |
| GET | /restaurants/{restaurant_id}/menu | Get menu |
| POST | /profiles/ | Create profile |
| GET | /profiles/{user_id} | Get profile |
| POST | /cart/add | Add item |
| GET | /cart/{user_id} | View cart |
| POST | /cart/preview | Preview cart |
| POST | /orders/place | Place order |
| GET | /orders/{order_id} | Track order |

## 7. Technology Choices

- Python: Main programming language.
- FastAPI: REST API framework.
- SQLite: Lightweight database for the prototype.
- JSON and CSV: Restaurant and dish datasets.

SQLite was selected because it is simple to configure and suitable for local prototype development.

## 8. Future Improvements

- Implement MCP server and required MCP tools.
- Add evaluation token authentication.
- Add live deployment.
- Improve order tracking and cancellation.
- Add automated testing and evaluation.

---

**Project status:** Backend prototype implemented; MCP integration and deployment are pending.