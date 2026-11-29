"""测试数据的用户种子 —— users 的 INSERT 只有这一份。

为什么值得单独一个文件：十几个用例都要「先清库、再造人（和 AI）」，各写一条 INSERT
的结果是：字段一改到处修，而且总会有人忘了 type='human'（外键、登录态、权限判定都靠它）。
这里只做两件事：清 roots 的外键闭包、按同一套字段造用户；AI/群等业务行仍由各用例自己造。
"""
from __future__ import annotations

from sqlalchemy import text


async def reset_and_seed_users(db, specs, *, clear_roots: tuple[str, ...] = ("users", "agents")):
    """清库并造用户。specs = [(user_id, username[, type])]，type 默认 human。

    清库走 db_reset.clear（删外键闭包，测试库专用）；造完直接 commit，调用方接着造
    业务行即可。user_id 写死是用例的惯例（断言与跨表引用都靠它），别改成自增。
    """
    from db_reset import clear

    if clear_roots:
        await clear(db, *clear_roots)

    params = []
    for spec in specs:
        user_id, username = spec[0], spec[1]
        user_type = spec[2] if len(spec) > 2 else "human"
        params.append({"id": int(user_id), "username": str(username), "type": str(user_type)})
    if params:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, type) "
            "VALUES (:id, :username, 'x', :type)"), params)
    await db.commit()


async def seed_agent(db, *, agent_id: int, owner_id: int, name: str,
                     user_id: int | None = None, state: str = "active"):
    """造一个 AI 本体。user_id = 它在 users 里的影子账号（DM sender_id 等要用）。"""
    await db.execute(text(
        "INSERT INTO agents (id, owner_id, name, user_id, state) "
        "VALUES (:a, :o, :n, :u, :s)"),
        {"a": int(agent_id), "o": int(owner_id), "n": name,
         "u": int(user_id) if user_id is not None else None, "s": state})
    await db.commit()
