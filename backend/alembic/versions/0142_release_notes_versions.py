"""更新说明：记住「从哪一版升上来」与「每个管理员看过哪一版」

三列都是版本号字符串，不存 JSON——这里要的就是一个版本号，不是配置集合。

- system_settings.last_boot_version：每次启动写入当前 app_version；
- system_settings.release_notes_pending_from：升级那次启动把旧版本记在这里，且**不随后续
  重启覆盖**。只用 last_boot_version 会有一个跨重启丢失的缺陷：从 0.4.16 升到新版的第一次
  启动后 last 已是新版，管理员还没看到弹窗就又重启一次，比较结果变成「版本没变」，弹窗
  再也出不来；起点落库后，第二次重启仍能把他带到那一版说明。
- users.release_notes_seen_version：已读是用户级的，多个管理员各自弹一次。

只加列、可回滚。老实例升级后首次启动时 last_boot_version 为空，按首次安装处理（不弹）——
这里不写任何回填，因为「从哪一版升上来」对首次跑本迁移的实例已经无从得知。

Revision ID: 0142
Revises: 0141
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0142"
down_revision: Union[str, None] = "0141"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # batch 是为了 SQLite（那边 ALTER TABLE 加列会重建表）；PG 上是原地 ALTER
    with op.batch_alter_table("system_settings") as batch:
        batch.add_column(sa.Column(
            "last_boot_version", sa.String(length=32), nullable=True,
            comment="这台实例上次启动时的 app_version"))
        batch.add_column(sa.Column(
            "release_notes_pending_from", sa.String(length=32), nullable=True,
            comment="待管理员查看的更新说明起点版本（NULL=无待看）"))

    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column(
            "release_notes_seen_version", sa.String(length=32), nullable=True,
            comment="管理员看过的最后一个更新说明版本"))


def downgrade() -> None:
    # 按加的逆序删；两列都是纯记账，回滚不涉及数据还原
    with op.batch_alter_table("users") as batch:
        batch.drop_column("release_notes_seen_version")
    with op.batch_alter_table("system_settings") as batch:
        batch.drop_column("release_notes_pending_from")
        batch.drop_column("last_boot_version")
