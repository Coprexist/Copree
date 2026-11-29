"""
旧路径 /imports/uploads 的兼容别名 —— 通道本身已升为平台级的 /uploads。

为什么留：已发布的前端还在调 /imports/uploads，改名不能把别人正在用的接口删掉。
这里只做转发，不写业务（实现见 routers/uploads.py）。下一个版本周期连同前端的
调用点一起删掉，届时删掉本文件即可。
"""
from fastapi import APIRouter

from app.routers.uploads import router as uploads_router

router = APIRouter(prefix="/imports", tags=["分片上传"])

# include_in_schema=False：同一个接口不该在 /docs 里出现两份，新读者只该看到 /uploads
router.include_router(uploads_router, include_in_schema=False)
