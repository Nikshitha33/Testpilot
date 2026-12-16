from __future__ import annotations

import os

from fastapi import APIRouter, Header, HTTPException, Query, status


router = APIRouter(prefix="/demo/api", tags=["bundled demo API"])
USERS = {
    1: {"id": 1, "name": "Avery Chen", "email": "avery@example.test"},
    2: {"id": 2, "name": "Jordan Rivera", "email": "jordan@example.test"},
}
PRODUCTS = [
    {"id": 1, "name": "Field Notebook", "price": 12.5},
    {"id": 2, "name": "Precision Pen", "price": 8.0},
]
DEMO_TOKEN = os.environ.get("DEMO_BEARER_TOKEN", "testpilot-demo-token")


@router.get("/users")
def list_users(limit: int = Query(default=50, ge=1, le=50)):
    return list(USERS.values())[:limit]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(payload: dict):
    name = payload.get("name")
    email = payload.get("email")
    if not isinstance(name, str) or len(name) < 2 or not isinstance(email, str) or "@" not in email:
        raise HTTPException(status_code=400, detail="A valid name and email are required")
    user_id = max(USERS, default=0) + 1
    # The demo defect intentionally omits email so response-schema validation catches it.
    user = {"id": user_id, "name": name}
    USERS[user_id] = {"id": user_id, "name": name, "email": email}
    return user


@router.get("/users/{user_id}")
def get_user(user_id: int):
    user = USERS.get(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: dict):
    if user_id not in USERS:
        raise HTTPException(status_code=404, detail="User not found")
    name = payload.get("name")
    email = payload.get("email")
    if not isinstance(name, str) or len(name) < 2 or not isinstance(email, str) or "@" not in email:
        raise HTTPException(status_code=400, detail="A valid name and email are required")
    USERS[user_id] = {"id": user_id, "name": name, "email": email}
    return USERS[user_id]


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int):
    if USERS.pop(user_id, None) is None:
        raise HTTPException(status_code=404, detail="User not found")


@router.post("/auth/login")
def login(payload: dict):
    if payload.get("username") == "tester" and payload.get("password") == "demo-password":
        return {"access_token": DEMO_TOKEN, "token_type": "bearer"}
    raise HTTPException(status_code=401, detail="Invalid credentials")


@router.get("/products")
def list_products():
    return PRODUCTS


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def create_order(payload: dict, authorization: str | None = Header(default=None)):
    if authorization != f"Bearer {DEMO_TOKEN}":
        raise HTTPException(status_code=401, detail="Authentication required")
    product_id = payload.get("product_id")
    quantity = payload.get("quantity")
    if not isinstance(product_id, int) or product_id not in {product["id"] for product in PRODUCTS}:
        raise HTTPException(status_code=422, detail="Unknown product")
    if not isinstance(quantity, int) or not 1 <= quantity <= 20:
        raise HTTPException(status_code=422, detail="Quantity must be between 1 and 20")
    return {"id": 1, "product_id": product_id, "quantity": quantity}
