from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.domain.email import normalize_and_validate_email
from app.domain.user import Role, User


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    email: str = Field(json_schema_extra={"format": "email"})
    password: SecretStr = Field(min_length=8, max_length=128, repr=False)
    display_name: str = Field(alias="displayName", min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def normalized_email(cls, value):
        return normalize_and_validate_email(value)


class UserResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: UUID
    email: str = Field(json_schema_extra={"format": "email"})
    display_name: str = Field(alias="displayName")
    roles: tuple[Role, ...] = Field(min_length=1)
    created_at: datetime = Field(alias="createdAt")

    @classmethod
    def from_user(cls, user: User):
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            roles=user.roles,
            created_at=user.created_at,
        )


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    email: str = Field(json_schema_extra={"format": "email"})
    password: SecretStr = Field(repr=False)

    @field_validator("email")
    @classmethod
    def normalized_email(cls, value):
        return normalize_and_validate_email(value)


class TokenResponse(BaseModel):
    accessToken: str
    tokenType: Literal["Bearer"] = "Bearer"
    expiresIn: int = Field(default=900, ge=1)


class PublicJWK(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kty: Literal["RSA"]
    kid: str
    use: Literal["sig"]
    alg: Literal["RS256"]
    n: str
    e: str


class Jwks(BaseModel):
    keys: list[PublicJWK]


class UserRoles(BaseModel):
    model_config = ConfigDict(extra="forbid")

    userId: UUID
    roles: tuple[Role, ...] = Field(
        min_length=1,
        json_schema_extra={"uniqueItems": True},
        description="Orden lexicográfico ADMIN, CUSTOMER, EVENT_OWNER.",
    )

    @field_validator("roles")
    @classmethod
    def canonical_roles(cls, value):
        if len(value) != len(set(value)) or value != tuple(sorted(value)):
            raise ValueError("Invalid role list")
        return value
