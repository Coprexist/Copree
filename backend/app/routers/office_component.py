"""文档处理组件（LibreOffice）管理端点。

组件为可选能力：状态查询、后台安装、卸载与停用/启用。仅管理员可调用。
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.services.content import office_component as service
from app.utils.auth import require_admin

router = APIRouter(prefix="/admin/office", tags=["管理员"])


class ToggleRequest(BaseModel):
    enabled: bool


def _conflict(error: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(error))


@router.get("/component")
async def get_component(admin: dict = Depends(require_admin)):
    return service.component_status()


@router.post("/component/install")
async def install_component(admin: dict = Depends(require_admin)):
    try:
        return service.start_install()
    except service.OfficeComponentError as e:
        raise _conflict(e) from e


@router.post("/component/uninstall")
async def uninstall_component(admin: dict = Depends(require_admin)):
    try:
        return await service.uninstall_component()
    except service.OfficeComponentError as e:
        raise _conflict(e) from e


@router.post("/component/toggle")
async def toggle_component(request: ToggleRequest, admin: dict = Depends(require_admin)):
    return service.set_system_component_enabled(request.enabled)
