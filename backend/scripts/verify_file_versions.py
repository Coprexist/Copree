"""自检文件路径版本不变量（只读）。

检查项：
1. 同一 (owner_type, owner_id, path) 是否多于一个当前版本行（应为 0）；
2. 历史行（is_current=false）是否持有 physical_key（应为 0）；
3. 当前行声明的 physical_key 与磁盘 inode 是否一致（文件不在磁盘上的当前行跳过）；
4. 同一路径的当前行内容哈希是否一致（跨 owner 共享路径要求同一份内容）；
5. 磁盘存在但无 physical_key 的当前行数量（需运行 scripts/backfill_physical_key.py）。

存在 1、2、3、4 任一项时退出码为 1；第 5 项仅报告数量。
用法：
    docker exec -w /app ai_group_backend python scripts/verify_file_versions.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app.database import async_session  # noqa: E402
from app.services.content.file_service import physical_key_of  # noqa: E402


async def main() -> int:
    problems: list[str] = []
    async with async_session() as db:
        duplicates = (await db.execute(text(
            "SELECT owner_type, owner_id, path, count(*) FROM file_metadata "
            "WHERE is_current GROUP BY owner_type, owner_id, path HAVING count(*) > 1"
        ))).all()
        for owner_type, owner_id, path, count in duplicates:
            problems.append(f"重复当前行: {owner_type}:{owner_id} {path} × {count}")

        historical_keyed = (await db.execute(text(
            "SELECT count(*) FROM file_metadata WHERE NOT is_current AND physical_key IS NOT NULL"
        ))).scalar_one()
        if historical_keyed:
            problems.append(f"历史行持有物理键: {historical_keyed} 行")

        shared_conflicts = (await db.execute(text(
            "SELECT path, count(DISTINCT content_hash) FROM file_metadata "
            "WHERE is_current AND content_hash IS NOT NULL GROUP BY path "
            "HAVING count(DISTINCT content_hash) > 1"
        ))).all()
        for path, count in shared_conflicts:
            problems.append(f"同一路径存在不同内容的当前行: {path}（{count} 种内容哈希）")

        rows = (await db.execute(text(
            "SELECT id, path, physical_key FROM file_metadata WHERE is_current"
        ))).all()
        key_mismatch = 0
        missing_keys = 0
        for _fid, path, key in rows:
            actual = physical_key_of(path)
            if actual is None:
                continue
            if key is None:
                missing_keys += 1
            elif key != actual:
                key_mismatch += 1
                if key_mismatch <= 20:
                    problems.append(f"物理键与磁盘不一致: id={_fid} path={path} key={key} actual={actual}")
        if key_mismatch > 20:
            problems.append(f"物理键与磁盘不一致合计 {key_mismatch} 行")

    if problems:
        print(f"发现 {len(problems)} 项问题：")
        for item in problems:
            print(f"- {item}")
        return 1
    print("文件路径版本不变量正常：当前版本唯一、历史行无物理键、当前行物理键与磁盘一致。")
    print(f"磁盘存在但尚缺物理键的当前行：{missing_keys} 行（运行 scripts/backfill_physical_key.py 补齐）")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
