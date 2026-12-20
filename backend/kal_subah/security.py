"""Cognito access-token validation and explicit local reviewer access."""
from __future__ import annotations

import hmac
import re
from functools import lru_cache

import jwt
from fastapi import HTTPException, Request

from .settings import settings


@lru_cache(maxsize=4)
def _jwks(url: str):
    return jwt.PyJWKClient(url, cache_jwk_set=True, lifespan=300, timeout=5)


async def identity(request: Request, reviewer: bool = False) -> dict:
    if settings.auth_mode == "local":
        token = request.headers.get("x-local-admin", "")
        if not hmac.compare_digest(token, settings.local_admin_token):
            raise HTTPException(401, "Use the local development session supplied by /api/config")
        return {"sub": "local-developer", "groups": ["reviewers"], "email": None, "local": True}
    if settings.auth_mode == "public":
        raise HTTPException(401, "Reviewer and account sign-in require Cognito or running Kal Subah locally.")
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer ") or len(authorization) > 12000:
        raise HTTPException(401, "Sign in to continue")
    token = authorization[7:]
    issuer = f"https://cognito-idp.{settings.region}.amazonaws.com/{settings.cognito_user_pool_id}"
    try:
        key = _jwks(issuer + "/.well-known/jwks.json").get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=issuer, options={"verify_aud": False, "require": ["exp", "iat", "sub", "iss", "token_use", "client_id"]}, leeway=30)
        if claims.get("token_use") != "access" or claims.get("client_id") != settings.cognito_client_id:
            raise ValueError("Wrong token use or client")
        groups = claims.get("cognito:groups", [])
        if not isinstance(groups, list):
            raise ValueError("Invalid groups")
        if reviewer and "reviewers" not in groups:
            raise HTTPException(403, "This action requires membership in the reviewers group")
        return {"sub": claims["sub"], "groups": groups, "access_token": token, "local": False}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(401, "The sign-in session is expired or invalid; sign in again") from exc


def verified_email(who: dict) -> str:
    if who.get("local"):
        raise HTTPException(400, "Email subscriptions require a verified Cognito account on the AWS deployment")
    import boto3
    try:
        user = boto3.client("cognito-idp", region_name=settings.region).get_user(AccessToken=who["access_token"])
        attributes = {a["Name"]: a["Value"] for a in user.get("UserAttributes", [])}
        email = attributes.get("email", "")
        if attributes.get("email_verified") != "true" or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise ValueError("Verified email required")
        return email
    except Exception as exc:
        raise HTTPException(400, "Verify your Cognito email and sign in with the aws.cognito.signin.user.admin scope before enabling email") from exc
