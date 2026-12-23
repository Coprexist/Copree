"""补齐历史文件的物理键（file_metadata.physical_key）。

为什么需要：physical_key 是 0120 才加的列，而它是「这两行是不是同一份字节」的唯一凭据——
ai_fetch_attachment 用 os.link 收附件时会多建一行元数据、size 照抄原件，不按物理键去重就把
一份文件算成两份用量，清掉原件也释放不了磁盘（设计 docs/dev/message_storage_and_cleanup.md §5.7）。
Postgres 看不到 inode，所以只能由这个脚本对着磁盘 stat 一遍。

口径（迁移 0165 之后）：当前版本行由 is_current 标记，同一 (owner_type, owner_id, path)
至多一行为当前行。脚本对每个当前行对照磁盘 stat 结果：为空时补键，与磁盘不一致时刷新键
（数据卷设备号变化会让旧键的 st_dev 失效），文件不在磁盘上时清空键。同一路径跨 owner
共享同一份字节时，各占用者的当前行 stat 到同一个 inode，因此得到同一个键。历史行
（is_current=false）不持有字节，脚本清空其上误留的物理键。

幂等：已与磁盘一致的键不修改。文件不在磁盘上的当前行保持 physical_key 为 NULL，
不编造假键。
用法（迁移 0165 之后）：
    docker exec -w /app ai_group_backend python scripts/backfill_physical_key.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select, text  # noqa: E402

from app.database import async_session  # noqa: E402
from app.models.file import FileMetadata  # noqa: E402
from app.services.content.file_service import physical_key_of  # noqa: E402


async def main() -> None:
    async with async_session() as db:
        cleared = (await db.execute(
            text(
                "UPDATE file_metadata SET physical_key = NULL "
                "WHERE is_current = false AND physical_key IS NOT NULL"
            )
        )).rowcount or 0

        rows = (await db.execute(
            select(FileMetadata)
            .where(FileMetadata.is_current.is_(True))
            .order_by(FileMetadata.path, FileMetadata.owner_type, FileMetadata.owner_id, FileMetadata.id.desc())
        )).scalars().all()
        filled = refreshed = missing = 0
        for row in rows:
            key = physical_key_of(row.path)
            if key is None:
                if row.physical_key is not None:
                    row.physical_key = None
                missing += 1
                continue
            if row.physical_key == key:
                continue
            if row.physical_key is None:
                filled += 1
            else:
                refreshed += 1
            row.physical_key = key
        await db.commit()
        print(
            f"补齐 {filled} 个当前版本行的物理键，刷新 {refreshed} 个与磁盘不一致的物理键；"
            f"{missing} 个当前版本行的文件不在磁盘上；清空 {cleared} 个历史行的物理键"
        )

        # 摘要口径：行数 vs 物理份数 vs 两种算法各自的字节数
        total_rows, total_bytes, distinct_keys = (await db.execute(text(
            "SELECT count(*), sum(size), count(DISTINCT COALESCE(physical_key, 'f:' || id)) "
            "FROM file_metadata WHERE is_current"
        ))).one()
        deduped_bytes = (await db.execute(text(
            "SELECT sum(size) FROM ("
            "  SELECT DISTINCT ON (COALESCE(physical_key, 'f:' || id)) size"
            "  FROM file_metadata WHERE is_current"
            "  ORDER BY COALESCE(physical_key, 'f:' || id), id"
            ") t"
        ))).scalar()
        print(
            f"当前行 {total_rows} 行 → 物理 {distinct_keys} 份；"
            f"按行累加 {total_bytes or 0} 字节，按物理去重 {deduped_bytes or 0} 字节"
        )


if __name__ == "__main__":
    asyncio.run(main())
