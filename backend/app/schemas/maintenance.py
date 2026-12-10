"""维护状态的对外契约。

形状只在这里定义一次：路由用它做 response_model，前端按它写 TS 类型。
历史上 `/maintenance-msg` 被「精简」过一次（CHANGELOG 3429：只留 msg + hard），
前端没跟上，软维护轮询从此永远判 false、硬维护的自定义文案刷新即丢。
所以这里把展示字段固定成模型——任何一方要改形状，先改这里，再改 TS 类型。
"""
from pydantic import BaseModel


class MaintenanceMessage(BaseModel):
    """维护公告的展示字段，只含要画到界面上的内容。

    非展示字段（文件路径、内部开关、时间戳）不放进来：这个接口匿名可访问，
    返回什么就等于公开什么。
    """

    hard_title: str = "服务维护中"
    hard_body: str = ""
    hard_color: str = "#f59e0b"
    hard_text_color: str = "#ffffff"
    hard_image: str = ""
    hard_style: str = "popup"
    soft_text: str = ""
    soft_color: str = "#f59e0b"
    soft_text_color: str = "#ffffff"
    soft_style: str = "banner"
    soft_once: bool = False


class MaintenanceState(BaseModel):
    """`GET /maintenance-msg` 的响应。

    `hard` 与 `soft` 是两个独立状态：前者拦请求（503），后者只加提示头。
    二者都不是「服务挂了」——服务不可达由 `SERVICE_UNAVAILABLE` 单独表达。
    """

    hard: bool
    soft: bool
    msg: MaintenanceMessage
