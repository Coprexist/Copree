"""维护状态公开接口的契约测试。

CHANGELOG 3429 那次「精简」把 /maintenance-msg 收成 {msg, hard}，前端仍按
{hard_title, soft_text, ...} 读。结果：软维护的 30 秒轮询永远判 false，硬维护的
自定义文案刷新即丢，而且没有任何测试报警——两侧各写各的，漂移是必然的。

这里把形状钉住：要改就先改 schemas/maintenance.py 与前端 TS 类型，再回来改断言。
"""
from app.schemas.maintenance import MaintenanceMessage, MaintenanceState
from app.services.infrastructure.maintenance import maintenance


def test_message_model_covers_every_ui_field():
    """前端会读的字段必须都在模型里，否则界面静默退回默认值。"""
    expected = {
        "hard_title", "hard_body", "hard_color", "hard_text_color", "hard_image", "hard_style",
        "soft_text", "soft_color", "soft_text_color", "soft_style", "soft_once",
    }
    assert expected <= set(MaintenanceMessage.model_fields)


def test_public_message_validates_against_model():
    """真实返回值必须能通过模型校验：多字段被忽略、少字段用默认值补齐。"""
    state = MaintenanceState.model_validate(maintenance.get_public_message())
    payload = state.model_dump()
    assert set(payload) == {"hard", "soft", "msg"}
    # soft 必须上报：它只加提示头、不拦请求，漏报会让前端轮询永远判不出开关
    assert isinstance(payload["soft"], bool)
    assert isinstance(payload["msg"], dict)
