"""额度改成定点小数：按秒计费扣的是零点几 credit，整数列会把零头吃掉

原来的 `users.api_credit` / `platform_gifted_credit` 是 Integer，而扣费代码算的是
小数（按 token 时最小 0.01，按秒时 30 秒 = 0.5）。赋给整型列时 PostgreSQL 会四舍五入：
扣 0.5 实际少 1，扣 0.01 实际不变——账目与余额从一开始就对不上。

换算成 NUMERIC(10,2)：两位小数够表达 0.01 credit，也够表达一次按秒结算的零头。
USING 显式转换，历史整数余额原样保留。

Revision ID: 0158
Revises: 0157
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0158"
down_revision: Union[str, None] = "0157"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "users", "api_credit",
        type_=sa.Numeric(10, 2), existing_type=sa.Integer(), existing_nullable=True,
        postgresql_using="api_credit::numeric(10,2)",
        comment="兑换码额度（credit，两位小数）",
    )
    op.alter_column(
        "users", "platform_gifted_credit",
        type_=sa.Numeric(10, 2), existing_type=sa.Integer(), existing_nullable=True,
        postgresql_using="platform_gifted_credit::numeric(10,2)",
        comment="平台赠送额度（credit，两位小数）",
    )


def downgrade() -> None:
    op.alter_column(
        "users", "api_credit",
        type_=sa.Integer(), existing_type=sa.Numeric(10, 2), existing_nullable=True,
        postgresql_using="round(api_credit)::integer",
    )
    op.alter_column(
        "users", "platform_gifted_credit",
        type_=sa.Integer(), existing_type=sa.Numeric(10, 2), existing_nullable=True,
        postgresql_using="round(platform_gifted_credit)::integer",
    )
