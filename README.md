# Twiggy Genie 🍔

**Order food from any AI assistant, over MCP.**

Twiggy Genie is an AI-powered food-ordering project designed to let AI assistants interact with restaurant data, menus, shopping carts, and food orders through structured APIs and Model Context Protocol (MCP) tools.

## 🚀 Project Goal

Build a food-ordering assistant that can:
- Search restaurants by city and cuisine.
- Browse restaurant menus.
- Add dishes to a shopping cart.
- Check cart details and preview orders.
- Place and track food orders.
- Support dietary preferences and allergen checks.

## 🛠️ Technology Stack

- Python
- FastAPI
- SQLite
- JSON and CSV restaurant datasets
- Model Context Protocol (MCP) – planned integration

## 📁 Project Structure

```text
TWIGGY_GENIE/
├── backend/
│   ├── main.py
│   ├── database.py
│   ├── cart.py
│   ├── profile.py
│   ├── orders.py
│   └── requirements.txt
├── data/
│   ├── restaurants.json
│   ├── dishes.json
│   ├── intents.json
│   └── README.md
├── inspect_dataset.py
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

### 3. Activate it (Windows PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r backend/requirements.txt
```

### 5. Start the backend

```powershell
cd backend
python -m uvicorn main:app --reload --port 8000
```

### 6. Open the API documentation

Visit:

http://127.0.0.1:8000/docs

## 📌 Current Implementation Status

- [x] FastAPI backend
- [x] Restaurant search and menu retrieval
- [x] User dietary profiles
- [x] Cart management
- [x] Order preview and confirmation
- [x] Order placement and tracking
- [x] Order cancellation
- [x] MCP server integration
- [x] Nine MCP tools implemented
- [x] Explicit user approval before placing orders
- [x] Local end-to-end testing

## 🔒 Security

- Local database and virtual environments are excluded from Git.
- API keys and environment files should never be committed.
- Food allergies and dietary preferences are checked by the backend.

## 👨‍💻 Author

**Gadi Venkata Gowtham Kumar Reddy**

GitHub: https://github.com/gadigowthamreddy-design

---

*Twiggy Genie is currently under development.*
