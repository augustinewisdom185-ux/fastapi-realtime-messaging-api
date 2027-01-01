from datetime import datetime, timedelta, timezone
from uuid import UUID
import bcrypt
import jwt
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/users/login")


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


def create_access_token(user_id: UUID) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expiration
    )
    payload = {
        "sub": str(user_id),
        "exp": expire,
    }
    secret = (
        settings.secret_key.get_secret_value()
        if hasattr(settings.secret_key, "get_secret_value")
        else settings.secret_key
    )
    return jwt.encode(payload, secret, algorithm=settings.algorithm)


def decode_token_user_id(token: str) -> UUID:
    secret = (
        settings.secret_key.get_secret_value()
        if hasattr(settings.secret_key, "get_secret_value")
        else settings.secret_key
    )
    try:
        payload = jwt.decode(token, secret, algorithms=[settings.algorithm])
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise ValueError("Missing subject claim")
        return UUID(user_id_str)
    except (InvalidTokenError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    user_id = decode_token_user_id(token)
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


def get_ws_user(
    token: str = Query(...),
    db: Session = Depends(get_db),
) -> User | None:
    try:
        user_id = decode_token_user_id(token)
    except HTTPException:
        return None
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    db.close()  # do not hold a connection while the socket is open
    return user
