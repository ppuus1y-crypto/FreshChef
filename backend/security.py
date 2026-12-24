"""Session-backed authentication (DB half). JWT primitives moved to backend.kernel.security;
they are re-exported here so existing imports keep working until identity/ is extracted."""
from contextlib import contextmanager
from datetime import timedelta
import secrets
import jwt
from sqlalchemy import select
from .kernel.db import transaction
from .kernel.security import (  # noqa: F401
    APIError, fail, invalid, unauthorized, now, key, digest, Claims, require, TTL, bearer)
from .models import User, Admin, UserSession, AdminSession

ROLES={"user":(User,UserSession,"user_id"),"admin":(Admin,AdminSession,"admin_id")}

def issue(session, role, principal_id):
    expiry=now()+timedelta(seconds=TTL)
    token=jwt.encode({"sub":str(principal_id),"role":role,"jti":secrets.token_hex(16),
                      "iat":int(now().timestamp()),"exp":int(expiry.timestamp()),
                      "iss":"freshchef-api","aud":"freshchef-"+role},key(),algorithm="HS256")
    _,model,fk=ROLES[role]
    session.add(model(**{fk:principal_id},token_hash=digest(token),expires_at=expiry))
    return {"access_token":token,"token_type":"Bearer","expires_in":TTL}

@contextmanager
def authorized(claims:Claims):
    principal,model,fk=ROLES[claims.role]
    with transaction() as session:
        row=session.scalar(select(principal).where(principal.id==claims.ident).with_for_update())
        if row is None:
            unauthorized()
        active=session.scalar(select(model).where(getattr(model,fk)==claims.ident,
            model.token_hash==claims.token_hash,model.revoked_at.is_(None),model.expires_at>now()))
        if active is None:
            unauthorized()
        yield session,row,active
