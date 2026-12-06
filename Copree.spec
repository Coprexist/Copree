import json
from pathlib import Path

# 产品名与图标来自仓库根的 branding.json（唯一来源）：改名/换图标只动那份 JSON。
# 注意真正的打包入口在发布仓 Copree-Releases（scripts/stage.sh 会用它覆盖本文件），
# 这份留在主仓是为了本地能直接 pyinstaller 验证，取值口径与发布仓保持一致。
_BRANDING = json.loads(Path('branding.json').read_text(encoding='utf-8'))
_BRAND_NAME = _BRANDING['product']
_APP_ICON_SPEC = _BRANDING['icons']['app']
_APP_ICON_DIR = Path(_APP_ICON_SPEC['master']).parent.as_posix()
_APP_ICON_STEM = _APP_ICON_SPEC.get('stem') or Path(_APP_ICON_SPEC['master']).stem.replace('-512', '')
_APP_ICON = _APP_ICON_DIR + '/' + _APP_ICON_STEM + '.ico'

from PyInstaller.utils.hooks import collect_submodules, collect_data_files
from PyInstaller.utils.hooks import collect_submodules
# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

# 随包 Python 运行时：由 scripts/python_runtime.py fetch 产出，frozen 后脚本沙箱靠它起子进程。
# 目录不存在时跳过 —— 本地不跑脚本沙箱也能打包，只是产物里没有 run_script。
_RUNTIME_DATAS = []
_runtime_dir = Path('runtime/python')
if _runtime_dir.is_dir():
    _RUNTIME_DATAS.append((_runtime_dir.as_posix(), 'python'))

a = Analysis(
    ['run_packaged.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('backend/app', 'app'),
        ('frontend/dist', 'frontend/dist'),
        (_APP_ICON, _APP_ICON_DIR),
    ] + _RUNTIME_DATAS + collect_data_files('customtkinter')
      # tzdata 只有数据文件没有模块逻辑：Windows 上没有系统时区库，
      # zoneinfo 全靠它，漏了就是 ZoneInfoNotFoundError（私信触发回复时直接崩）
      + collect_data_files('tzdata'),
    hiddenimports=[
        'tzdata',
        'customtkinter',
        'customtkinter',
        'pystray',
        'pydantic_settings',
        'sqlalchemy',
        'sqlalchemy.dialects.sqlite',
        'sqlalchemy.dialects.sqlite.aiosqlite',
        'aiosqlite',
        'greenlet',
        'fastapi.middleware.cors',
        'fastapi.staticfiles',
        'passlib.context',
        'passlib.hash.bcrypt',
        'passlib.hash.sha256_crypt',
        'jose',
        'jose.jwt',
        'jose.jws',
        'jose.jwe',
        'httpx',
        'PIL',
        'bcrypt',
        'python_multipart',
        'cryptography.fernet',
    ] + collect_submodules('passlib', filter=lambda name: not name.startswith('passlib.tests')) + collect_submodules('jose'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'pytest',
        'mypy',
        'hypothesis',
        'IPython',
        'trio',
        'uvloop',
        'winloop',
        'psycopg2',
        'psycopg',
        'asyncpg',
        'pymysql',
        'mysql',
        'oracledb',
        'cx_Oracle',
        'gunicorn',
        'watchfiles',
        'wsproto',
        'werkzeug',
        'python_socks',
        'yaml',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=_BRAND_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=_APP_ICON,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name=_BRAND_NAME,
)
