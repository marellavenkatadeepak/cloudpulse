"""Pydantic request models for the CloudPulse API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def normalise_url(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("URL is required")
    if len(value) > 2048:
        raise ValueError("URL is too long")
    if "://" not in value:
        value = "https://" + value
    return value


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Enter a valid email address")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class MonitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)
    method: Literal["GET", "HEAD"] = "GET"
    expected_status: int = Field(200, ge=0, le=599)
    interval_seconds: int = Field(300, ge=60, le=86400)
    timeout_seconds: float = Field(10, ge=1, le=60)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("url")
    @classmethod
    def clean_url(cls, value: str) -> str:
        return normalise_url(value)


class MonitorUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    url: str | None = Field(None, min_length=1, max_length=2048)
    method: Literal["GET", "HEAD"] | None = None
    expected_status: int | None = Field(None, ge=0, le=599)
    interval_seconds: int | None = Field(None, ge=60, le=86400)
    timeout_seconds: float | None = Field(None, ge=1, le=60)
    active: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("url")
    @classmethod
    def clean_url(cls, value: str | None) -> str | None:
        return normalise_url(value) if value is not None else value
