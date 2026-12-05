# JWT settings
import os
from datetime import datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from pathyderm.db.orm import User, get_db

SECRET_KEY = os.getenv(
    "SECRET_KEY", "dev-only-insecure-change-me"
)  # In production, use a secure key and store in environment variables
if os.getenv("PATHYDERM_ENV", "dev") == "prod" or os.getenv("APP_ENV") == "production":
    if SECRET_KEY == "dev-only-insecure-change-me":
        raise RuntimeError(
            "SECRET_KEY must be set to a strong random value in production "
            "(PATHYDERM_ENV=prod); refusing to start with the dev placeholder."
        )
ALGORITHM = "HS256"
# Set expiration to 14 days by default, or use environment variable
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24 * 14))

# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


# Verify password
def verify_password(plain_password, hashed_password):
    import logging

    logger = logging.getLogger("pathrag")

    try:
        if isinstance(hashed_password, str):
            hashed_password = hashed_password.encode("utf-8")
        if isinstance(plain_password, str):
            plain_password = plain_password.encode("utf-8")

        result = bcrypt.checkpw(plain_password, hashed_password)
        if not result:
            logger.debug(f"Password check failed - hash length: {len(hashed_password)}")
        return result
    except Exception as e:
        logger.error(f"Error verifying password: {e!s}")
        return False


# Hash password
def get_password_hash(password):
    if isinstance(password, str):
        password = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password, salt).decode("utf-8")


# Get user by username
def get_user(db: Session, username: str):
    return db.query(User).filter(User.username == username).first()


# Authenticate user
def authenticate_user(db: Session, username: str, password: str):
    import logging

    logger = logging.getLogger("pathrag")

    user = get_user(db, username)
    if not user:
        logger.warning(f"User not found: {username}")
        return False

    logger.info(f"User found: {username}, checking password...")
    password_valid = verify_password(password, user.hashed_password)
    if not password_valid:
        logger.warning(f"Password verification failed for user: {username}")
        return False

    logger.info(f"Authentication successful for user: {username}")
    return user


# Create access token
def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


# Get current user
async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    import logging

    logger = logging.getLogger("pathrag")

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            logger.warning("Token payload missing 'sub' field")
            raise credentials_exception
    except jwt.PyJWTError as e:
        logger.warning(f"JWT validation failed: {e!s}")
        raise credentials_exception

    user = get_user(db, username=username)
    if user is None:
        logger.warning(f"User not found for token: {username}")
        raise credentials_exception
    return user


# Get current active user
async def get_current_active_user(current_user: User = Depends(get_current_user)):
    return current_user
