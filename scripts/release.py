#!/usr/bin/env python3
"""发版三步：check / archive / tag / verify（外加 version：只打印版本号，给 CI 用）。

发版原来是一串靠记忆拼起来的动作：改版本号、写 CHANGELOG、打 tag、推两个仓库、盯三个平台的
构建、再人工核对产物与 latest。这里面绝大多数是**判据**，判据该写进代码而不是每次重新想一遍：

- 版本号只在一处定义：`backend/app/config.py::app_version`（tag 必须与它一致）；
- CHANGELOG 必须有这个版本段（发版前把 `[未发布]` 归档）；
- 打 tag 时关键文件不能有未提交改动（否则 tag 里的 CHANGELOG/版本号和你以为的不是一份）；
- 推送 tag 之后由 `.github/workflows/release.yml` 校验 tag==app_version 并通知发布仓构建，
  **不需要**在发布仓里再手工打一次同名 tag。

用法（仓库根目录）：

    python scripts/release.py check              # 只读预检
    python scripts/release.py check --tests      # 预检 + 跑全量后端测试（需要后端容器与 .env）
    python scripts/release.py archive            # 把 [未发布] 归档成 ## [vX] - 日期
    python scripts/release.py tag --push         # 打注释 tag 并推主仓（推 tag 即触发发布仓构建）
    python scripts/release.py verify             # 发布后核对产物与 latest

退出码：0 表示全部通过；1 表示有 ✘（check 会一次列全，不必逐条试）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "backend" / "app" / "config.py"
CHANGELOG = ROOT / "CHANGELOG.md"
# 更新说明（面向管理员，与 CHANGELOG 分工见 docs/dev/release_notes.md）：文件名 = app_version
RELEASE_NOTES = ROOT / "backend" / "app" / "resources" / "release_notes"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
RELEASE_REPO = "Coprexist/Copree-Releases"
# 发版关键文件：这些文件带着未提交改动就打 tag，等于把"你以为的内容"和 tag 里的内容分开
CRITICAL_PATHS = (
    "branding.json",
    "backend/app/config.py",
    "CHANGELOG.md",
    "backend/app/resources/release_notes/",
    ".github/workflows/release.yml",
    "scripts/release.py",
    "frontend/package.json",
)

_OK, _BAD, _WARN = "✔", "✘", "·"


def _run(*args: str, check: bool = False, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=check, timeout=timeout)


def read_version() -> str:
    """版本号唯一来源：config.py 的 app_version 默认值。"""
    text = CONFIG.read_text(encoding="utf-8")
    found = re.search(r'^\s*app_version:\s*str\s*=\s*"([^"]+)"', text, re.M)
    if not found:
        raise SystemExit(f"✘ 在 {CONFIG.relative_to(ROOT)} 里找不到 app_version —— 版本号必须只有一个出处")
    return found.group(1)


def cmd_version(args: argparse.Namespace) -> int:
    """只打印版本号：给 CI 用的机器可读出口。

    为什么要有它：tag 闸门（.github/workflows/release.yml）也要读这个版本号。
    那边若自己再写一条 sed 正则，就是同一个知识两处实现——改了一处忘另一处，
    表现正是"tag 与 app_version 不一致"这种最难查的错。所以 CI 也走这一处。
    """
    print(args.version or read_version())
    return 0


def tag_exists(version: str) -> bool:
    return _run("git", "rev-parse", "--verify", "--quiet", f"refs/tags/v{version}").returncode == 0


def tag_exists_remote(version: str) -> bool:
    try:
        return bool(_run("git", "ls-remote", "--tags", "origin",
                         f"refs/tags/v{version}", timeout=15).stdout.strip())
    except (subprocess.TimeoutExpired, OSError):
        return False        # 离线/远端不可达时以本地 tag 为准，别让预检卡住


def changelog_has_release(version: str) -> bool:
    text = CHANGELOG.read_text(encoding="utf-8")
    return re.search(rf"^## \[v?{re.escape(version)}\]", text, re.M) is not None


def dirty_critical_paths() -> list[str]:
    status = _run("git", "status", "--porcelain").stdout.splitlines()
    dirty = {line[3:].strip().strip('"') for line in status if len(line) > 3}
    return sorted(p for p in CRITICAL_PATHS if p in dirty)


def _changelog_section(version: str) -> str:
    """取 CHANGELOG 里该版本段的正文（当 tag 注释用：产物页面能直接看到这版改了什么）。"""
    text = CHANGELOG.read_text(encoding="utf-8")
    found = re.search(rf"^## \[v?{re.escape(version)}\].*$", text, re.M)
    if not found:
        return f"v{version}"
    rest = text[found.end():]
    end = re.search(r"^## \[", rest, re.M)
    body = (rest[: end.start()] if end else rest).strip()
    return f"v{version}\n\n{body}"[:6000]


def cmd_check(args: argparse.Namespace) -> int:
    version = args.version or read_version()
    problems: list[str] = []
    print(f"{_OK} 版本号 {version}（唯一来源 backend/app/config.py::app_version）")

    if args.version and args.version != read_version():
        problems.append(f"config.py 里是 {read_version()}，与 --version {args.version} 不一致")
        print(f"{_BAD} 版本号与 --version 不一致")

    if tag_exists(version) or tag_exists_remote(version):
        problems.append(f"tag v{version} 已存在：版本号不能复用，先把 app_version 改成新版本")
        print(f"{_BAD} tag v{version} 已存在")
    else:
        print(f"{_OK} tag v{version} 未被占用")

    if changelog_has_release(version):
        print(f"{_OK} CHANGELOG 有 v{version} 段")
    else:
        problems.append(f"CHANGELOG 没有 ## [v{version}] 段：先 archive 归档 [未发布]")
        print(f"{_BAD} CHANGELOG 缺少 v{version} 段")

    note = RELEASE_NOTES / f"{version}.md"
    if note.is_file() and note.stat().st_size > 0:
        print(f"{_OK} 更新说明 {note.relative_to(ROOT)} 存在")
    else:
        problems.append(f"缺少更新说明 {note.relative_to(ROOT)}：管理员升级后靠它知道这版能做什么")
        print(f"{_BAD} 缺少更新说明 {note.relative_to(ROOT)}")

    dirty = dirty_critical_paths()
    if not dirty:
        print(f"{_OK} 发版关键文件都已提交")
    elif getattr(args, "allow_dirty", False):
        print(f"{_WARN} 关键文件有未提交改动（已用 --allow-dirty 放行，它们不会进 tag）：{'、'.join(dirty)}")
    else:
        problems.append("发版关键文件有未提交改动：" + "、".join(dirty)
                        + "（确认它们不在本次发布里可加 --allow-dirty）")
        print(f"{_BAD} 关键文件有未提交改动：{'、'.join(dirty)}")

    brand = _run(sys.executable, "scripts/check_brand_assets.py")
    if brand.returncode == 0:
        print(f"{_OK} 品牌资产与安装脚本一致")
    else:
        problems.append("品牌资产检查未通过：python scripts/check_brand_assets.py")
        print(f"{_BAD} 品牌资产检查未通过")
        print(brand.stdout.rstrip())

    others = [line for line in _run("git", "status", "--porcelain").stdout.splitlines() if line]
    if len(others) > len(dirty):
        print(f"{_WARN} 工作区还有 {len(others) - len(dirty)} 处其它未提交改动（不会进 tag，确认与本次发版无关即可）")

    if RELEASE_WORKFLOW.exists():
        print(f"{_OK} 发布流程文件 {RELEASE_WORKFLOW.relative_to(ROOT)} 存在")
    else:
        problems.append(f"缺少 {RELEASE_WORKFLOW.relative_to(ROOT)}：tag 推上去也不会有人构建")
        print(f"{_BAD} 缺少 {RELEASE_WORKFLOW.relative_to(ROOT)}")

    if args.tests:
        print("…… 跑全量后端测试（约 70 秒）")
        ok = _run_tests()
        if not ok:
            problems.append("全量后端测试未通过")
        print(f"{_OK if ok else _BAD} 全量后端测试")
    else:
        print(f"{_WARN} 跳过了全量后端测试（加 --tests 一起跑）")

    if problems:
        print("\n需要先解决：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("\n预检通过：可以 python scripts/release.py tag --push")
    return 0


def _run_tests() -> bool:
    """按 docs/guides/test_strategy.md 的口径跑全量（容器内、指向 _test 库）。

    优先 pytest：镜像里默认没有它，装了就用权威口径。没装时退回最小运行器
    （`tests/run_without_pytest.py`），并把它不支持的 fixture 记为跳过——
    「跑不了」不是「没通过」，否则发版预检会永远红。
    """
    if not shutil.which("docker"):
        print(f"{_BAD} 没有 docker，跑不了容器内测试")
        return False
    env_file = ROOT / ".env"
    password = ""
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("DB_PASSWORD="):
                password = line.split("=", 1)[1].strip()
                break
    if not password:
        print(f"{_BAD} 读不到 .env 里的 DB_PASSWORD")
        return False
    url = f"postgresql+asyncpg://ai_chat:{password}@ai_group_postgres:5432/ai_group_chat_test"
    sync = url.replace("+asyncpg", "")
    envs = ("-e", f"TEST_DATABASE_URL={url}", "-e", f"TEST_DATABASE_URL_SYNC={sync}")

    has_pytest = _run(
        "docker", "exec", "ai_group_backend", "python", "-c",
        "import pytest, pytest_asyncio, pytest_timeout",
    ).returncode == 0
    if has_pytest:
        print("  运行器：pytest（权威口径）")
        result = _run(
            "docker", "exec", "-w", "/app", *envs,
            "ai_group_backend", "python", "-m", "pytest", "tests", "-q", "--timeout=90",
        )
        lines = [line for line in result.stdout.strip().splitlines() if line.strip()]
        print("  " + (lines[-1] if lines else (result.stderr or "").strip()[-300:]))
        return result.returncode == 0

    print(f"{_WARN} 容器内没有 pytest，退回最小运行器（不支持 monkeypatch 一类 fixture，那些用例记为 SKIP）")
    result = _run(
        "docker", "exec", "-w", "/app", *envs,
        "ai_group_backend", "python", "tests/run_without_pytest.py",
    )
    tail = [line for line in result.stdout.splitlines() if line.startswith("RESULT")]
    print("  " + (tail[-1] if tail else (result.stdout or result.stderr).strip()[-300:]))
    return "failed=0" in (tail[-1] if tail else "")


def cmd_archive(args: argparse.Namespace) -> int:
    """把 [未发布] 的条目归档成 ## [vX] - 日期，并留一个空的 [未发布]。"""
    version = args.version or read_version()
    text = CHANGELOG.read_text(encoding="utf-8")
    if changelog_has_release(version):
        print(f"{_BAD} CHANGELOG 已有 v{version} 段，不重复归档")
        return 1
    if "## [未发布]" not in text:
        print(f"{_BAD} CHANGELOG 里没有 ## [未发布]")
        return 1
    # 归档前先让 CHANGELOG 自己校验结构：分节重复、空节、顺序错了，归档进历史后更难改
    gate = _run(sys.executable, str(ROOT / "scripts" / "changelog.py"), "check", "--quiet")
    if gate.returncode != 0:
        print(f"{_BAD} CHANGELOG 结构有问题，先跑 scripts/changelog.py check 修掉再归档：")
        print((gate.stdout or gate.stderr).strip()[:800])
        return 1
    today = args.date or dt.date.today().isoformat()
    text = text.replace("## [未发布]", f"## [未发布]\n\n## [v{version}] - {today}", 1)
    CHANGELOG.write_text(text, encoding="utf-8")
    print(f"{_OK} 已归档：## [v{version}] - {today}（上面留了一个空的 [未发布]）")
    return 0


def cmd_tag(args: argparse.Namespace) -> int:
    version = args.version or read_version()
    if cmd_check(argparse.Namespace(version=version, tests=False,
                                    allow_dirty=args.allow_dirty)) != 0:
        print("\n预检没过，不打 tag。")
        return 1
    message = _changelog_section(version)
    _run("git", "tag", "-a", f"v{version}", "-m", message, check=True)
    print(f"{_OK} 已打注释 tag v{version}")
    if not args.push:
        print("\n下一步（确认无误后）：")
        print("  git push origin HEAD:main")
        print(f"  git push origin v{version}")
        return 0
    for command in (("git", "push", "origin", "HEAD:main"), ("git", "push", "origin", f"v{version}")):
        done = _run(*command)
        if done.returncode != 0:
            print(f"{_BAD} {' '.join(command)} 失败：{done.stderr.strip()[:300]}")
            return 1
        print(f"{_OK} {' '.join(command)}")
    print("\n已推送：release.yml 会校验 tag==app_version 后通知发布仓构建三平台，用 verify 跟结果。")
    return 0


def _get_json(url: str, *, api: bool = False) -> dict | list:
    """取一段 JSON。api=True 走 GitHub 形状的请求头，需要 token 时读 GITHUB_TOKEN/GH_TOKEN。"""
    headers = {"User-Agent": "copree-release",
               "Accept": "application/vnd.github+json" if api else "application/json"}
    request = urllib.request.Request(url, headers=headers)
    if api:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=20) as resp:      # noqa: S310 —— 稳定 URL 常量
        return json.loads(resp.read().decode())


def _check_site(site: str, version: str, problems: list[str]) -> None:
    """核对已部署的 Copree 实例的 update-status 响应。"""
    url = site.rstrip("/") + "/api/system/update-status"
    try:
        payload = _get_json(url)
    except urllib.error.URLError as exc:
        message = f"站点 update-status 取不到：{url}（{exc}）"
        print(f"{_BAD} {message}")
        problems.append(message)
        return
    except ValueError:
        message = (
            f"站点 update-status 返回的不是 JSON：{url}。"
            "--site 应指向已部署的 Copree 实例；官网 coprexist.com 是静态站，不提供该接口。"
        )
        print(f"{_BAD} {message}")
        problems.append(message)
        return
    if not isinstance(payload, dict) or "current" not in payload or "latest" not in payload:
        message = f"站点 update-status 返回结构缺少 current / latest：{url}"
        print(f"{_BAD} {message}")
        problems.append(message)
        return
    current = payload.get("current")
    latest = payload.get("latest")
    print(f"{_OK} 站点 update-status：当前 {current} / 最新 {latest}")
    if latest != version:
        print(
            f"{_WARN} 站点 latest 不是 {version}（服务端缓存 TTL 1 小时；"
            "可在管理面板执行立即检查）"
        )


def cmd_verify(args: argparse.Namespace) -> int:
    version = args.version or read_version()
    tag = f"v{version}"
    problems: list[str] = []
    try:
        releases = _get_json(f"https://api.github.com/repos/{args.repo}/releases?per_page=20", api=True)
    except urllib.error.URLError as e:
        print(f"{_BAD} 拉不到发布列表：{e}")
        return 1
    found = next((r for r in releases if r.get("tag_name") == tag), None)
    if not found:
        problems.append(f"{args.repo} 里还没有 {tag} 的 Release（构建可能仍在跑）")
        print(f"{_BAD} 没有 {tag} 的 Release")
    else:
        print(f"{_OK} Release {tag} 存在")
        assets = found.get("assets") or []
        for asset in assets:
            size = int(asset.get("size") or 0)
            mark = _OK if size > 0 else _BAD
            if size <= 0:
                problems.append(f"产物 {asset.get('name')} 是空文件")
            print(f"{mark} {asset.get('name')}  {size / 1024 / 1024:.1f} MB")
        if len(assets) < 3:
            problems.append(f"产物只有 {len(assets)} 个，三平台应有 3 个")
        if found.get("draft") or found.get("prerelease"):
            print(f"{_WARN} 这条 Release 仍是 draft/prerelease（stable 渠道不会推给用户）")

    latest = _get_json(f"https://api.github.com/repos/{args.repo}/releases/latest", api=True)
    if latest.get("tag_name") == tag:
        print(f"{_OK} latest 指向 {tag}")
    else:
        problems.append(f"latest 仍指向 {latest.get('tag_name')}")
        print(f"{_BAD} latest 指向 {latest.get('tag_name')}")

    if args.site:
        _check_site(args.site, version, problems)

    if problems:
        print("\n还没齐：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("\n发布核对通过。")
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """对当前版本重新发起一次发布仓构建。

    推 tag 之后主仓的 Release Tag Gate 会用 RELEASE_DISPATCH_TOKEN 通知发布仓。secret 只能
    写不能读，过期或轮换之后 Tag Gate 的 dispatch 步骤会失败，构建请求没有发出。重跑那条
    workflow 只会再失败一次（token 没变），最短的补救路径是这条命令：直接调发布仓的
    repository_dispatch，不必记 API 与 payload 的结构。secret 的轮换方法见
    docs/dev/release.md。

    发布仓还有一条定时轮询做兜底，但它依赖 GitHub 的 schedule 调度——实测可能长时间不触发
    （2026-12-02 连续多个 cron 点都没跑），所以不能把它当成发版的唯一保障。
    """
    version = args.version or read_version()
    tag = f"v{version}"
    if not tag_exists_remote(version):
        print(f"{_BAD} 远程没有 tag {tag}：先 python scripts/release.py tag --push")
        return 1
    payload = json.dumps({"event_type": args.event, "client_payload": {"tag": tag}})
    result = subprocess.run(
        ["gh", "api", f"repos/{args.repo}/dispatches", "-X", "POST", "--input", "-"],
        input=payload, text=True, capture_output=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        print(f"{_BAD} 通知发布仓失败：{detail[-1] if detail else '未知错误'}")
        print("  本机 gh 未登录或没有该仓库权限时也会这样：gh auth status / gh auth login")
        return 1
    print(f"{_OK} 已通知 {args.repo} 构建 {tag}")
    print(f"  跟踪：gh run list --repo {args.repo} --limit 3")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copree 发版三步（check / archive / tag / verify）；version 只打印 app_version",
    )
    # --version 挂成每个子命令都能用：archive --version 0.4.16 这种读法最顺，
    # 不必记 argparse 的"参数要放在子命令前面"。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--version", help="目标版本号（默认读 config.py 的 app_version）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    check = sub.add_parser("check", parents=[common], help="只读预检，不改任何东西")
    check.add_argument("--tests", action="store_true", help="顺带跑全量后端测试")
    check.add_argument("--allow-dirty", action="store_true",
                       help="承认发版关键文件里的未提交改动不在本次发布里")
    check.set_defaults(func=cmd_check)

    archive = sub.add_parser("archive", parents=[common], help="把 [未发布] 归档成 ## [vX] - 日期")
    archive.add_argument("--date", help="归档日期（默认今天）")
    archive.set_defaults(func=cmd_archive)

    tag = sub.add_parser("tag", parents=[common], help="打注释 tag（--push 连主仓一起推）")
    tag.add_argument("--push", action="store_true", help="推 main 与 tag（推 tag 会触发发布仓构建）")
    tag.add_argument("--allow-dirty", action="store_true", help="同 check 的 --allow-dirty")
    tag.set_defaults(func=cmd_tag)

    version = sub.add_parser("version", parents=[common], help="只打印 app_version（给 CI 与脚本取用）")
    version.set_defaults(func=cmd_version)

    verify = sub.add_parser("verify", parents=[common], help="发布后核对产物、latest 与站点版本")
    verify.add_argument("--repo", default=RELEASE_REPO, help=f"发布仓（默认 {RELEASE_REPO}）")
    verify.add_argument("--site", help="已部署的 Copree 实例地址，如 http://127.0.0.1:5228（可选）")
    verify.set_defaults(func=cmd_verify)

    resume = sub.add_parser("resume", parents=[common], help="对当前版本重新发起发布仓构建（补发用）")
    resume.add_argument("--repo", default=RELEASE_REPO, help=f"发布仓（默认 {RELEASE_REPO}）")
    resume.add_argument("--event", default="release", help="repository_dispatch 的 event_type")
    resume.set_defaults(func=cmd_resume)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
