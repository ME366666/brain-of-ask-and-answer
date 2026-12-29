"""Course token header, with Bearer compatibility for existing clients."""
from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

token_header = APIKeyHeader(name="token", auto_error=False)
bearer = HTTPBearer(auto_error=False)


async def credentials(token=Depends(token_header), auth=Depends(bearer)):
    if token and auth and token != auth.credentials:
        raise HTTPException(401, "登录凭证冲突，请重新登录")
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token) if token else auth
