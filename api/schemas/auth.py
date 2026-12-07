from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["doctor", "admin"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    role: Role


class LoginResult(BaseModel):
    access_token: str
    role: Role
    display_name: str
    expires_at: datetime


class CurrentUser(BaseModel):
    username: str
    display_name: str
    role: Role
