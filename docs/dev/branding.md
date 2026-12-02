# 品牌（Branding）：名字与图标的唯一来源

产品名、启动器/安装器图标、发布资产名，全部写在仓库根的 `branding.json`。改名、换图标
只动这一份 JSON，其余位置都读它——不存在「改一个漏一个」。

## 为什么收敛到一份 JSON

2026-10-29 把启动器从 AIsChat 改名 Copree 时，品牌串散落在安装器脚本、PyInstaller spec、
桌面 GUI、源码安装脚本里，一次改名要改六处；漏一处不会构建失败，只会在用户桌面上留下
两套名字（或者更糟：一个乱码的快捷方式）。2026-12-02 首发预览版又踩了同类问题——安装器
脚本里的中文因为缺 BOM 全变乱码，第一屏与桌面快捷方式名字都坏了。

所以现在的规则是：**能读 JSON 的读 JSON，读不了的由守卫比对**。

## 三个图标集，各自独立

| 图标集 | 用在哪 | 产物 |
|---|---|---|
| `site` | 站点 favicon、登录页与侧栏的品牌图 | `coprexist-icon-{32,180,192,288}.png`（SVG 手绘，不由脚本生成） |
| `app` | 启动器 exe、macOS dmg、任务栏与托盘 | `coprexist-app.ico`（九档内嵌）、`coprexist-app.icns` |
| `installer` | Windows 安装向导的窗口与任务栏图标 | `coprexist-installer.ico` |

三者可以指向不同的主图——「以后启动器图标和主站 logo 不一样」只改 `branding.json` 里
`icons.app.master`，不用动代码。同理，安装器想单独用一张图，改 `icons.installer.master`。

## 改名的标准动作

| 步骤 | 做什么 |
|---|---|
| 1 | 改 `branding.json` 的 `product` 与 `product_label`；产物文件名在 `assets` 里 |
| 2 | `python scripts/make_app_icons.py`（只有换主图才需要，纯改名可跳过） |
| 3 | `python scripts/check_brand_assets.py`：漏改的地方会点名 |
| 4 | 打包时 `scripts/render_brand.py`（发布仓）把它渲染成 `brand.nsh` 给安装器 |

`scripts/install.bat` 与 `scripts/create-shortcuts.ps1` 读不了 JSON（批处理与一次性脚本），
守卫会把它们的字面量与 `branding.json` 比对，不一致直接红——红灯优于桌面上两套名字。

## 换图标

主图是 `frontend/public/brand/coprexist-icon-2048.png`（2048 母图）。替换主图后跑一次
生成脚本，所有尺寸——32/180/192/288/512 的 PNG、ICO 九档、ICNS——都从母图派生。
**512 也是产物，不是手工放置的源**：母图与产物分开，才不会出现「512 是手放的、其它尺寸
是算出来的」这种两套来源。

三条必须记住的约束：

1. **逐级二分之一下采样**。从 2048 一次缩到 16 是 128 倍下采样，滤波核的负瓣会在圆环边缘
   振铃、在渐变上留条纹。每次只缩一半，每一级都做一次低通。
2. **不要给小尺寸补锐化**。UnsharpMask 会把源图渐变的每一级台阶都加强，条纹反而更明显
   （2026-12-02 反馈）。逐级下采样之后边缘已经够干净，16px 的清楚程度是物理极限。
3. **母图本身不能带 banding**。渐变量化到 8bit 后会留下肉眼可见的竖向台阶；小尺寸会把它
   平均掉，但 256 这一档（启动器窗口的 logo、桌面大图标视图用的就是它）会原样带出来。
   母图必须是平滑的渐变——2026-12-02 就是把 512 换成了干净的 2048 才根治。

```bash
python scripts/make_app_icons.py    # 生成 branding.json 里声明的全部图标集产物
python scripts/check_brand_assets.py  # 检查档位是否齐、安装脚本是否跟上
```

## 守卫

| 闸 | 位置 | 管什么 |
|---|---|---|
| `check_brand_assets.py` | 主仓 `scripts/` | 图标产物齐全、ICO 九档、PNG 齐、`.bat` 纯 ASCII+CRLF、`.ps1` 带 BOM 且指定图标、安装脚本字面量与品牌定义一致 |
| `check_installer.py` | 发布仓 `scripts/` | installer.nsi 带 BOM、品牌全走 `brand.nsh`、MUI 文案 define 在页面宏之前、图标真的存在 |

两条闸都做过负向验证：去掉 BOM、写死品牌名、把文案 define 移到页面宏之后，各自都会红。

## 相关文件

| 文件 | 角色 |
|---|---|
| `branding.json` | 唯一来源 |
| `scripts/make_app_icons.py` | 主图 → PNG / ICO / ICNS |
| `scripts/check_brand_assets.py` | 主仓守卫 |
| 发布仓 `scripts/render_brand.py` | branding.json → `brand.nsh` |
| 发布仓 `scripts/check_installer.py` | 安装器守卫 |
| 发布仓 `installer.nsi` | 只认 `BRAND_*` 变量 |
| 发布仓 `Copree.spec`、`gui_app/main.py` | 产品名与图标运行期读 `branding.json` |
