# Twiggy Genie 🍔

**Order food from any AI assistant, over MCP.**

Twiggy Genie is an AI-powered food-ordering application that allows AI assistants to interact with restaurant data, menus, shopping carts, and food orders through the Model Context Protocol (MCP).

## 🚀 Project Features

- Search restaurants by city and cuisine.
- Browse restaurant menus.
- Add dishes to a shopping cart.
- View and clear the cart.
- Preview orders before confirmation.
- Require explicit user approval before placing orders.
- Place and track food orders.
- Cancel orders.
- Support dietary preferences and allergen checks.

## 🛠️ Technology Stack

- Python
- FastAPI
- Streamlit
- SQLite
- Model Context Protocol (MCP)
- JSON and CSV datasets

## 📁 Project Structure

```text
TWIGGY_GENIE/
├── backend/
│   ├── cart.py
│   ├── database.py
│   ├── main.py
│   ├── mcp_server.py
│   ├── orders.py
│   ├── profile.py
│   ├── test_mcp.py
│   └── requirements.txt
├── data/
│   ├── restaurants.json
│   ├── dishes.json
│   ├── intents.json
│   └── README.md
├── app.py
├── inspect_dataset.py
├── ARCHITECTURE.md
├── README.md
└── .gitignore
```

## ⚙️ Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/gadigowthamreddy-design/twiggy-genie.git
cd twiggy-genie
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Install dependencies

```bash
.venv\Scripts\activate
pip install -r backend/requirements.txt
pip install streamlit
```

### 4. Start the MCP server

Open a terminal:

```bash
cd backend
.venv\Scripts\python.exe mcp_server.py
```

### 5. Start the Streamlit application

Open another terminal in the project root:

```bash
.venv\Scripts\python.exe -m streamlit run app.py
```

## 🔧 MCP Integration

MCP endpoint:

```text
http://127.0.0.1:8001/mcp
```

### Implemented MCP Tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `clear_cart`
6. `preview_order`
7. `place_order`
8. `track_order`
9. `cancel_order`

## 📌 Current Implementation Status

- [x] FastAPI backend
- [x] Restaurant search and menu retrieval
- [x] User dietary profiles
- [x] Cart management
- [x] Order preview and confirmation
- [x] Explicit user approval before placing orders
- [x] Order placement and tracking
- [x] Order cancellation
- [x] MCP server integration
- [x] Nine MCP tools implemented
- [x] Local end-to-end testing

## 🔒 Security

- Local database and virtual environments are excluded from Git.
- API keys, access tokens, and environment files should never be committed.
- Dietary preferences and food allergies are checked by the backend.

## 👨‍💻 Author

**Gadi Venkata Gowtham Kumar Reddy**

GitHub: https://github.com/gadigowthamreddy-design

---

**Twiggy Genie – Food ordering through AI assistants using MCP.**
