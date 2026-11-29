"""运行时文件布局 —— 数据根目录与它下面的子目录只在这里定义一次。

根目录取自 settings.data_dir（不配 DATA_DIR 时按部署布局推：容器内 /app/data、宿主机 <repo>/data，
容器内那份另由 compose 钉死）。子目录名以前散落在十来个模块里各写各的（Path("data/worlds") 这种）：
进程从别的 cwd 启动就会在别处再写一份数据（backend/data/worlds 就是这么出现的），而插件与商城
那几处读的是宿主视角的 DATA_DIR，在容器里根本不存在。要挪数据根只改一处，要加目录也只在这里加。

路径在 import 时解析一次；测试由 conftest 把 DATA_DIR 指向临时目录，早于任何 app 模块的导入。
"""
from pathlib import Path

from app.config import settings

DATA_DIR = Path(settings.data_dir)

# 每个 AI 的文件空间：附件、记忆、脚本沙箱都在它下面，file_* 工具与 run_script 共用这一条边界
AGENTS_DIR = DATA_DIR / "agents"
# 世界：{id}/ 是代码区与沙箱工作目录，{id}/data/ 是数据区
WORLDS_DIR = DATA_DIR / "worlds"
# 设计侧技能库（造物主全局共享；与「世界内颁布的 skills/」不是一回事）
AI_SKILLS_DIR = DATA_DIR / "world_ai_skills"
# 用户安装的插件与安装包仓库（内置插件在 backend/plugins，不走这里）
PLUGINS_DIR = DATA_DIR / "plugins"
PLUGIN_PACKAGES_DIR = DATA_DIR / "plugin_packages"
# 插件私有数据根：plugins/<id>/ 是代码（覆盖安装会被替换），插件自己的状态放这里。
# 目录名 = 插件 id，由 plugins/<id>/plugin.py 自己决定写什么（B 站订阅就是这样存的）。
PLUGIN_DATA_DIR = DATA_DIR / "plugin_data"
# 分片上传的临时落盘区（见 routers/uploads.py）：{upload_id}/ 放 meta.json 与分片，
# 聚合后生成 {upload_id}.bin。不写系统临时目录——容器重建后还要能续传，
# 清理也只需要扫这一个目录。导入只是第一个使用者，通道本身不认识业务。
UPLOAD_CHUNKS_DIR = DATA_DIR / "uploads" / "chunks"
# 世界商城：商品包
MARKET_DIR = DATA_DIR / "market"
# 备份、全局共享记忆、主题投票
BACKUPS_DIR = DATA_DIR / "backups"
SHARED_MEMORIES_DIR = DATA_DIR / "shared_memories"
THEME_VOTES_FILE = DATA_DIR / "theme_votes.json"
THEME_VOTES_R2_FILE = DATA_DIR / "theme_votes_r2.json"


# ── 实体目录：根下的 {id} 目录也只在下面两个函数里拼 ──
# 各模块自己拼（`WORLDS_DIR / str(id)`）时，只要有一处写法不同（漏 resolve、多一级目录），
# 就会出现「同一个世界两份文件、文件不见了」，所以一律走这两个入口。

def world_dir(world_id: int) -> Path:
    """某个世界的目录（代码区 + 数据区）"""
    return (WORLDS_DIR / str(world_id)).resolve()


def agent_dir(agent_id: int) -> Path:
    """某个 AI 的文件空间（同时是它的代码沙箱目录）

    agent_id 是 agents.id（AI 本体 id），不是虚拟账号 users.id；调用方不要先换算。
    """
    return (AGENTS_DIR / str(agent_id)).resolve()
