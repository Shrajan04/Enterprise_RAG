# ================================================================
# File: main.py
#
# Purpose:
# Entry point of the FastAPI application.
#
# Responsibilities:
# - Creates the FastAPI application instance.
# - Registers API endpoints (or routers in larger projects).
# - Receives HTTP requests from the client.
# - Coordinates request handling using schemas, database, and services.
#
# Flow:
# Client --> FastAPI --> Business Logic --> Database --> Response
# ================================================================

from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from database.dependencies import get_db
from Schemas.user import UserCreate, UserLogin, AdminLogin
import secrets
from config.settings import settings

from models.user import User
from utils.security import hash_password, verify_password

from utils.jwt_handler import create_access_token

from utils.auth import get_current_user, require_admin
 

from routes.documents import router as document_router

from routes.chat import router as chat_router

from routes.shared_documents import router as shared_router



app = FastAPI(
    title=settings.app_name,
    version=settings.app_version
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(document_router)

app.include_router(chat_router)

app.include_router(shared_router)




@app.post("/login")
def login(
    user: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    existing_user = (
        db.query(User).filter(User.email == user.username).first()
    )
    if not existing_user:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
     )
    if not verify_password(user.password, existing_user.password):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )
    token = create_access_token(
    data={
        "sub": existing_user.email
    }
    )

    return {
    "access_token": token,
    "token_type": "bearer"
    }

@app.post("/admin/login")
def admin_login(body: AdminLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email).first()

    key_ok = secrets.compare_digest(
        body.admin_key.encode(), settings.admin_secret_key.encode()
    )
    if (
        not user
        or not user.is_admin
        or not verify_password(body.password, user.password)
        or not key_ok
    ):
        raise HTTPException(status_code=401, detail="Invalid admin credentials")

    token = create_access_token(data={"sub": user.email, "admin": True})
    return {"access_token": token, "token_type": "bearer"}


@app.post("/admin/users")
def admin_create_user(
    user: UserCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(User).filter(User.email == user.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if db.query(User).filter(User.username == user.username).first():
        raise HTTPException(status_code=400, detail="Username already taken")

    new_user = User(
        username=user.username,
        email=user.email,
        password=hash_password(user.password),
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"message": "User created", "user_id": new_user.id}

@app.get("/profile")
def profile(
    current_user: User = Depends(get_current_user)
    ):
    return {
        "username": current_user.username,
        "email": current_user.email
      }