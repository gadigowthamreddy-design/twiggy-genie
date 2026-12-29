
import sqlite3
import hashlib

from pathlib import Path
from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials


DB_PATH = Path(__file__).resolve().parent / "twiggy.db"

security = HTTPBearer(auto_error=False)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def hash_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication token required."
        )

    token = credentials.credentials.strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication token cannot be empty."
        )

    token_hash = hash_token(token)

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

    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Authentication database error."
        ) from error

    finally:
        conn.close()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication token."
        )

    return user["user_id"]


def verify_user(requested_user_id, authenticated_user_id):
    if requested_user_id != authenticated_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's data."
        )

    return True
