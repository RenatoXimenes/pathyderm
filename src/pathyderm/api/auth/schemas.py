from datetime import datetime

from pydantic import BaseModel, EmailStr


# Token schema
class Token(BaseModel):
    access_token: str
    token_type: str


# Token data schema
class TokenData(BaseModel):
    username: str | None = None


# User base schema
class UserBase(BaseModel):
    username: str
    email: EmailStr


# User creation schema
class UserCreate(UserBase):
    password: str


# User schema
class User(UserBase):
    id: int
    created_at: datetime
    theme: str | None = None

    class Config:
        from_attributes = True


# User in DB schema
class UserInDB(User):
    hashed_password: str

    class Config:
        from_attributes = True


# Login schema
class Login(BaseModel):
    username: str
    password: str
