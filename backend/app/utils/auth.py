"""
认证工具模块
- 密码哈希/验证
- JWT 令牌生成/验证
- 请求 IP 追踪（contextvar，供审计日志使用）
"""
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
from jose import JWTError, jwt
from fastapi import Depends, HTTPException, status, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.utils.result import Result
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.database import get_db

# 请求 IP 追踪（contextvar，中间件在 main.py 中写入）
_current_request_ip: ContextVar[str | None] = ContextVar("_current_request_ip", default=None)


def set_current_request_ip(ip: str | None) -> None:
    _current_request_ip.set(ip)


def get_current_request_ip() -> str | None:
    return _current_request_ip.get()

# 密码哈希上下文
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# HTTP Bearer 安全方案
security = HTTPBearer(auto_error=False)


def _truncate_password(password: str) -> str:
    """bcrypt 限制密码最大 72 字节，逐字符截断以确保不切割多字节 Unicode"""
    while len(password.encode("utf-8")) > 72:
        password = password[:-1]
    return password


def hash_password(password: str) -> str:
    """对密码进行哈希"""
    return pwd_context.hash(_truncate_password(password))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    return pwd_context.verify(_truncate_password(plain_password), hashed_password)


def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
    """创建 JWT 访问令牌"""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(days=settings.jwt_expire_days)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Result[dict, str]:
    """解码 JWT 令牌，返回 Result[dict, str]"""
    try:
        payload = jwt.decode(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
        return Result.success(payload)
    except jwt.ExpiredSignatureError:
        return Result.failure("token 已过期")
    except JWTError as e:
        return Result.failure(f"token 无效: {e}")


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    token: str | None = Query(None, description="JWT 令牌（URL 参数兼容，用于 img/link 场景）"),
) -> dict:
    """
    FastAPI 依赖：从 JWT 中获取当前用户信息。
    支持 Authorization: Bearer <token> 头部或 ?token=<token> 查询参数。
    返回 {"user_id": int, "username": str, "role": str}
    """
    raw = None
    if credentials is not None:
        raw = credentials.credentials
    elif token:
        raw = token

    if raw is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少认证令牌",
        )

    payload_result = decode_access_token(raw)
    if payload_result.is_err():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=payload_result.error,
        )
    payload = payload_result.ok

    # 确认票据（typ=confirm）不是登录态：它没有 user_id，正常也会在下面被挡，
    # 但那样报的是「令牌数据不完整」，会把人往错误方向带。显式拒绝，说清是什么。
    if payload.get("typ") == "confirm":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="这是确认票据，不是登录态；请用登录令牌调用",
        )

    user_id = payload.get("user_id")
    username = payload.get("username")
    role = payload.get("role", "user")

    if user_id is None or username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌数据不完整",
        )

    # 记录活动时间戳（用于在线状态判断）
    from app.services.infrastructure.online_tracker import record_activity
    record_activity(int(user_id))

    # auth_type 说明「这次是怎么进来的」：登录态与个人令牌（cpt_）共用同一个依赖，
    # 但管理接口只认登录态（见 require_admin 的短路），审计也要靠它区分操作者身份。
    return {"user_id": int(user_id), "username": username, "role": role, "auth_type": "login"}


async def load_user_role(db: AsyncSession, user_id: int) -> str | None:
    """从 DB 读取用户当前角色。

    权限判定的唯一角色来源：JWT 里的 role 是签发时的快照，降权后旧 token 在
    有效期内仍带 admin，所以凡是以角色为条件的校验都必须走这里。
    """
    from app.models.user import User as UserModel
    result = await db.execute(select(UserModel.role).where(UserModel.id == user_id))
    return result.scalar_one_or_none()


async def require_admin(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """FastAPI 依赖：要求管理员权限（角色以 DB 为准）

    个人令牌一律不放行：下面的 load_user_role 查的是「这个人在库里是什么角色」，
    与用什么凭据进来无关——不短路的话，一个 admin 用户的个人令牌就能调管理接口，
    等于把管理权限复制进一把可能被泄进 CI 日志的字符串里。
    """
    if current_user.get("auth_type") == "token":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="个人令牌不能访问管理接口",
        )
    if await load_user_role(db, current_user["user_id"]) != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return current_user
