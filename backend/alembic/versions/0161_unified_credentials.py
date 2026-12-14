"""统一凭据存储：两张表各一列加密 JSON，删除旧 Key 列

凭据只有一个存储结构：user_api_providers.credentials_encrypted 与
user_api_profiles.credentials_encrypted 存 Fernet 加密的 JSON，键由认证方案声明。
原有的 default_api_key_encrypted / api_key_encrypted 值搬成 {"api_key": ...} 后删除。

迁移依赖当前 ENCRYPTION_KEY 解密旧值：解不开的行走不过迁移，避免无提示地丢弃凭据。

Revision ID: 0161
Revises: 0160
"""
from typing import Sequence, Union

import json

import sqlalchemy as sa
from alembic import op

revision: str = "0161"
down_revision: Union[str, None] = "0160"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 表名、旧列名
_TABLES = (
    ("user_api_providers", "default_api_key_encrypted"),
    ("user_api_profiles", "api_key_encrypted"),
)

_COMMENTS = {
    "user_api_providers": "这家的默认凭据（Fernet 加密的 JSON，键由认证方案声明）；"
                          "名下配置档没填凭据时整组使用；只对这一家有效，不跨厂商回落",
    "user_api_profiles": "这条配置档的凭据（Fernet 加密的 JSON，键由认证方案声明）；"
                         "空 = 使用所属厂商的默认凭据",
}


def upgrade() -> None:
    from app.utils.crypto import decrypt_secret, encrypt_secret

    bind = op.get_bind()
    for table, old_column in _TABLES:
        op.add_column(
            table,
            sa.Column("credentials_encrypted", sa.Text(), nullable=True,
                      comment=_COMMENTS[table]),
        )
        rows = bind.execute(sa.text(
            f"SELECT id, {old_column} AS secret FROM {table} "
            f"WHERE coalesce({old_column}, '') <> ''"
        )).mappings().all()
        for row in rows:
            try:
                key = decrypt_secret(row["secret"])
            except Exception as err:
                raise RuntimeError(
                    f"{table}#{row['id']} 的旧 Key 无法解密："
                    "请确认 ENCRYPTION_KEY 与数据一致后再迁移"
                ) from err
            payload = json.dumps({"api_key": key}, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":"))
            bind.execute(
                sa.text(f"UPDATE {table} SET credentials_encrypted = :payload WHERE id = :id"),
                {"payload": encrypt_secret(payload), "id": row["id"]},
            )
        op.drop_column(table, old_column)


def downgrade() -> None:
    from app.utils.crypto import decrypt_secret, encrypt_secret

    bind = op.get_bind()
    for table, old_column in _TABLES:
        op.add_column(table, sa.Column(old_column, sa.Text(), nullable=True))
        rows = bind.execute(sa.text(
            f"SELECT id, credentials_encrypted AS payload FROM {table} "
            "WHERE coalesce(credentials_encrypted, '') <> ''"
        )).mappings().all()
        for row in rows:
            values = json.loads(decrypt_secret(row["payload"]))
            key = str(values.get("api_key") or "")
            if key:
                bind.execute(
                    sa.text(f"UPDATE {table} SET {old_column} = :secret WHERE id = :id"),
                    {"secret": encrypt_secret(key), "id": row["id"]},
                )
        op.drop_column(table, "credentials_encrypted")
