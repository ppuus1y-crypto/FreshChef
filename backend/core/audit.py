"""Admin audit trail written in the caller's transaction."""
from ..models import AdminLog


def audit(session,ident,actor,action,result,detail=""):
    session.add(AdminLog(admin_id=ident,actor=actor,action=action,result=result,detail=detail))
