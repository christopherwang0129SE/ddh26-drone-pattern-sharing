"""Module 3: PyJWT authentication and Role-Based Access Control (RBAC).

Uses standard HS256 JWT tokens for demo roles without building custom PKI
or full IAM infrastructure.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

RoleName = Literal["facility_operator", "regional_analyst", "auditor_admin"]

ALLOWED_ROLES = {"facility_operator", "regional_analyst", "auditor_admin"}

bearer_scheme = HTTPBearer(auto_error=False)


def get_jwt_secret() -> str:
    """Read JWT signing secret from environment; use a >=32-byte fallback only in dev."""
    return os.getenv(
        "JWT_SECRET_KEY",
        "dev-only-jwt-secret-key-change-in-production-32b",
    )


def get_hmac_secret() -> str:
    """Read HMAC key used for pseudonymization and pattern fingerprinting."""
    return os.getenv("HMAC_SECRET_KEY", "dev-only-hmac-change-in-production")


def create_demo_token(
    subject: str,
    role: RoleName,
    facility_id: str | None = None,
    expires_minutes: int = 120,
) -> str:
    """Create a signed JWT token for demo/testing purposes."""
    if role not in ALLOWED_ROLES:
        raise ValueError(f"Unsupported role: {role}")

    now = datetime.now(timezone.utc)
    claims = {
        "sub": subject,
        "role": role,
        "facility_id": facility_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(claims, get_jwt_secret(), algorithm="HS256")


def decode_and_verify_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """FastAPI dependency that verifies Bearer JWT and returns decoded claims."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Bearer token",
        )

    token = credentials.credentials.strip()
    try:
        claims = jwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature or format",
        ) from exc

    role = claims.get("role")
    if role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role is not authorized",
        )

    return claims