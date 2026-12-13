# 配置与密钥自举

> 目标：**默认部署不需要用户做任何安全决定**，但进阶用户仍然完全可控。

## 一、为什么要有这一层

仓库里只要留下一个"能用"的默认口令（`change_me_please` 这类），就一定会有人拿它上线——
而这份代码是公开的，任何人都能读到同一组默认值，进而伪造管理员登录。反过来说，也不该逼用户先读懂
`.env` 才能启动：这会把人挡在第一步。

所以默认路径上不出现"需要用户改的密钥"：没给就生成，给了就用给的，给了公开默认值就拒绝启动。
open-webui 是同一个思路（它源码里写着 `No hardcoded fallback by design`，由启动脚本生成密钥）。

## 二、三层来源

每个密钥按下面的顺序解析，命中即停：

| 顺序 | 来源 | 谁用 | 说明 |
|---|---|---|---|
| 1 | 环境变量（`DB_PASSWORD` / `JWT_SECRET_KEY`） | 进阶用户 | 显式值优先，升级不改变行为 |
| 2 | 数据目录里的文件（`data/.secrets/`） | 所有人 | 上次生成/固化的值，重启后不变 |
| 3 | 自动生成并落盘 | 首次启动 | 随机值，`0600`，写进 `data/.secrets/` |
| 4 | 命中公开默认值 → **拒绝启动** | 误用默认值的人 | 文案里给两种改法，不静默替换 |

数据库口令还有一条捷径：如果 `DATABASE_URL` 里**自带口令**（指向外部库的进阶场景），
就完全按用户给的原样使用，跳过 1~3。

## 三、文件布局：谁写哪个文件

| 文件 | 写它的 | 放什么 |
|---|---|---|
| `.env` | 人（`cp .env.example .env` 即可，内容默认全空） | 想覆盖的值 |
| `data/.secrets/db_password` | `init` 容器 / 后端 | 数据库口令 |
| `data/.secrets/jwt_secret` | 后端 | JWT 签名密钥 |

生成的东西**不写回 `.env`**：那是人的输入，两个主人写同一个文件迟早对不上；而且容器看不到
宿主机上的 `.env`（少一个挂载 = 少一个攻击面）。`data/.secrets` 属于数据，跟 `data/postgres`
一起备份、一起迁移。

## 四、首次启动

```bash
cp .env.example .env      # 内容已全部留空，不需要编辑
docker compose up -d
```

`init` 容器先跑一次：`.secrets/db_password` 不存在就生成（或把 `.env` 里的 `DB_PASSWORD` 固化进去），
之后 postgres 的 `initdb` 与 backend 读的是**同一个文件**。JWT 密钥由 backend 首次启动时生成。

## 五、从旧版本升级

```bash
git pull
docker compose up -d --build    # 重建前端镜像（nginx）+ 重建容器 + init 固化密钥
```

旧部署的 `.env` 里有 `DB_PASSWORD`：`init` 会把它**原样写进文件**（不是另造一个），
所以已经用那个口令初始化过的数据卷仍然连得上，升级无感。

唯一需要人介入的情况：`.env` 里还是仓库公开的默认值。这时启动会被拒绝并打印改法——
因为数据库已经用那个口令初始化过，换口令必须走 `ALTER USER`，静默替换会连环失败：

```bash
# 1) 选一个随机口令，同时写进文件与数据库
NEW=$(openssl rand -hex 16)
docker compose exec -T postgres psql -U ai_chat -d ai_group_chat -c "ALTER USER ai_chat WITH PASSWORD '$NEW'"
printf '%s' "$NEW" > data/.secrets/db_password
# 2) 把 .env 里的 DB_PASSWORD 删掉或留空，再启动
docker compose up -d
```

## 六、进阶：可用的环境变量

| 变量 | 作用 |
|---|---|
| `DB_PASSWORD` | 显式指定数据库口令（覆盖文件与生成） |
| `DB_PASSWORD_FILE` | 从指定文件读数据库口令（K8s Secret 等） |
| `DATABASE_URL` / `DATABASE_URL_SYNC` | 完整连接串；**自带口令时以它为准**，指向外部库 |
| `JWT_SECRET_KEY` | 显式指定 JWT 密钥（换掉它 = 所有人登出） |

其余配置项仍是常规的"字段名大写即环境变量"（见 `app/config.py`），与这次改动无关。

## 七、备份与轮换

**备份**：`data/.secrets/` 在数据目录内，会随完整备份一起打包——这是刻意的：只有口令与
`data/postgres` 同时存在，恢复到新机器才连得上旧库。代价是**备份包本身就是凭据包**，
按机密文件保管（生成流程里已是 0600 的临时文件）。

**轮换**：三项的代价不同，不要一起换。

| 密钥 | 换掉的后果 | 换法 |
|---|---|---|
| `DB_PASSWORD` | 必须同时 `ALTER USER` 与改文件，否则后端连不上 | 见第五节命令 |
| `JWT_SECRET_KEY` | 所有已登录用户退出 | 删除 `data/.secrets/jwt_secret` 后重启（自动重新生成） |
| `ENCRYPTION_KEY` | **不要换**：API Key 等已加密数据用旧密钥加密，换了永久解不开 | 保持不动 |

## 八、和 open-webui 的异同

| | open-webui | 我们 |
|---|---|---|
| 代码里留默认值 | 不留（`No hardcoded fallback by design`） | 不留（公开过的值进拒绝名单） |
| 谁生成 | 启动脚本（`start.sh` / `serve`） | `init` 容器 + backend 自举 |
| 生成物写哪 | 数据目录 | `data/.secrets/` |
| 进阶覆盖 | 环境变量 | 环境变量 |

差别只在"多容器没有启动脚本这个位置"，所以用一个一次性容器补上。
