# gitsync v2.0 — 团队协作版

> 从"单人提交"到"团队协作"，一条命令搞定

---

## 🎯 一句话

**gitsync sync** — 拉取 + 提交 + 推送，一气呵成。不管你切到哪个分支，它都自动识别。

**gitsync clone \<url\>** — 新人一条命令加入团队项目。

---

## 🆚 v1.0 vs v2.0

| | v1.0 | v2.0 |
|------|------|------|
| 分支 | 只认 main/master | **自动识别当前分支** |
| 推送前 | 直接 push | **先 pull 再 push** |
| 冲突 | 无检测 | **智能检测 + 提示** |
| 提交信息 | 固定格式 | **可自定义模板（.gitsyncrc）** |
| 团队配置 | 无 | **.gitsyncrc 共享配置** |
| 分支保护 | 无 | **main/master 保护警告** |
| 新人上手 | 手动 clone | **gitsync clone 一键搞定** |
| 分享 | 手动传 | **gitsync share 生成指引** |

---

## 📦 安装

### 前置条件
- [Python](https://www.python.org/downloads/) 3.6+
- [Git](https://git-scm.com/downloads)
- [GitHub 账号](https://github.com)

### 一键安装
```bash
# 在 gitsync 目录下
setup.bat
```

### 手动配置
```bash
# 把 gitsync 目录加到 PATH
set GITHUB_TOKEN="你的token"
gitsync --help
```

> **GitHub Token 获取：**
> GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)
> 勾选 `repo` 权限

---

## 🚀 快速上手

### 场景一：我是项目创建者

```bash
# 1. 创建团队仓库
gitsync init ./myproject --team

# 2. 生成分享链接发给队友
gitsync share

# 3. 以后每次修改后
gitsync sync
```

### 场景二：我是队友（加入已有项目）

```bash
# 一条命令加入
gitsync clone https://github.com/user/project.git

# 以后每次修改后
gitsync sync
```

---

## 📖 完整命令

### 团队命令（v2.0 新增）

| 命令 | 作用 | 例子 |
|------|------|------|
| `gitsync sync [path]` | 拉取→提交→推送（分支感知） | `gitsync sync` |
| `gitsync sync -m "消息"` | 自定义提交信息 | `gitsync sync -m "feat: 添加登录"` |
| `gitsync clone <url>` | 加入团队项目 | `gitsync clone https://github.com/user/repo.git` |
| `gitsync status [path]` | 团队状态面板 | `gitsync status` |
| `gitsync share [path]` | 生成分享指引 | `gitsync share` |
| `gitsync team init` | 初始化团队配置 | `gitsync team init` |
| `gitsync team info` | 查看团队信息 | `gitsync team info` |
| `gitsync team onboard <url>` | 新人加盟 | `gitsync team onboard https://...` |
| `gitsync gitignore [path]` | 按项目类型生成 .gitignore | `gitsync gitignore` |

### 基础命令（v1.0 保留）

| 命令 | 作用 | 例子 |
|------|------|------|
| `gitsync init <path>` | 文件夹→GitHub仓库 | `gitsync init ./project` |
| `gitsync init <path> --team` | 同时创建团队配置 | `gitsync init ./project --team` |
| `gitsync register <path>` | 注册已有仓库 | `gitsync register ./my-repo` |
| `gitsync list` | 查看注册列表 | `gitsync list` |
| `gitsync watch [path]` | 自动监护（分支感知） | `gitsync watch` |
| `gitsync unregister <path>` | 移除注册 | `gitsync unregister ./my-repo` |

---

## 🧩 团队工作流

```
你的仓库（GitHub）                     队友的仓库
     │                                      │
     ├── main (受保护)                       ├── main (受保护)
     │   ├── feat/login                      │   ├── feat/api
     │   └── fix/bug-42                     │   └── docs/readme
     │                                      │
     ├── .gitsyncrc（团队配置）               ├── .gitsyncrc（自动同步）
     └── .gitignore                          └── .gitignore
```

### 日常开发流程

```bash
# 1. 每天开始：同步最新代码
gitsync sync

# 2. 创建功能分支
git checkout -b feature/你的功能

# 3. 写代码...

# 4. 提交并推送
gitsync sync -m "feat: 完成用户登录模块"

# 5. 去 GitHub 创建 Pull Request

# 6. 队友 Review 通过 → 合并到 main

# 7. 切回 main，同步
git checkout main
gitsync sync
```

---

## 🖥️ FPGA / Vivado 开发支持

FPGA 工程（Verilog / VHDL / Vivado / Quartus）会被自动识别，并生成合适的 `.gitignore`，避免把 Vivado 生成物（`.runs`、`.cache`、`.gen`、`.jou`、`.log` 等）提交到 Git。

### 常用命令

```bash
# 在工程根目录，自动识别类型并生成 .gitignore
gitsync gitignore

# 查看所有可用模板
gitsync gitignore --list

# 强制指定 Vivado 模板
gitsync gitignore --template fpga-vivado
```

### 自动识别的项目类型

| 模板名 | 适用场景 |
|------|------|
| `fpga-vivado` | Xilinx Vivado 工程（含 `.xpr`） |
| `fpga` | 通用 RTL：Verilog / VHDL / Quartus / Tcl 脚本 |
| `c` | C / C++（嵌入式固件） |
| `python` | Python 脚本 |

> 混合工程（例如 C + Verilog + Vivado + Python）会优先识别为 FPGA 模板——FPGA 模板本身已经涵盖了固件编译产物与 Python 脚本的忽略规则。

### .gitignore 会忽略的 Vivado 生成物

```text
*.runs/  *.cache/  *.gen/  *.sim/  *.ip_user_files/  *.hw/  *.Xil/
*.jou  *.log  *.str  *.bit  *.ltx
xsim.dir/  xvlog.*  xvhdl.*  xelab.*  xsim.*
```

> 需要跟踪发布用 bitstream 时，可在 `.gitignore` 中删除对应 `*.bit` 条目（文件内每条规则都可自行增删）。

---

## 🔧 .gitsyncrc 团队配置

项目根目录的 `.gitsyncrc` 文件（可提交到 git）定义了团队规范：

```json
{
  "version": "2.0",
  "project": "myproject",
  "team": [
    {"name": "alice", "role": "maintainer"},
    {"name": "bob", "role": "developer"}
  ],
  "rules": {
    "protect_branches": ["main", "master", "release/*"],
    "commit_style": "conventional",
    "commit_template": "{type}: {message}",
    "pull_before_push": true,
    "require_gpg_sign": false
  },
  "templates": {
    "gitignore": "fpga-vivado"
  },
  "onboarding": {
    "setup_commands": ["pip install -r requirements.txt"],
    "getting_started": "运行 gitsync sync 开始同步"
  }
}
```

---

## 🐛 常见问题

**Q: "non-fast-forward" 推送失败**
A: 队友在你之前推送了代码。再跑一次 `gitsync sync`，它会先拉取再推送。

**Q: 提示有冲突**
A: 你改了队友也改了的文件。手动解决：
```bash
git status              # 查看冲突文件
# 编辑冲突文件，删掉 <<<<<<< ======= >>>>>>> 标记
git add .
gitsync sync
```

**Q: 提示"保护分支"警告**
A: 你在 main/master 上直接提交。建议：
```bash
git checkout -b feature/xxx   # 创建功能分支
gitsync sync                  # 推送到功能分支
# 然后去 GitHub 创建 PR
```

**Q: 如何邀请队友？**
A: 在项目目录运行 `gitsync share`，复制输出发给队友。

---

> 💡 **提示：** 遇到任何问题，直接说 "帮我用 gitsync"，AI 会一步步引导你。
