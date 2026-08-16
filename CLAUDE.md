# gitsync v2.0 — 团队协作版

## 这是什么
这是一个**面向团队的Git仓库同步工具**，让Git初学者也能参与团队协作：
- `gitsync sync` → 拉取+提交+推送，分支感知，一气呵成
- `gitsync clone <url>` → 新人一条命令加入团队项目
- `gitsync share` → 生成分享指引
- `gitsync team init` → 初始化团队配置（生成 .gitsyncrc）
- `gitsync gitignore` → 按项目类型生成 .gitignore（支持 FPGA/Vivado）

v2.0 相比 v1.0 的核心升级：
- 分支感知（不再硬编码 main/master）
- 先 pull 再 push（避免 non-fast-forward 冲突）
- .gitsyncrc 团队共享配置
- 保护分支警告
- 新人一键上手

## 目录结构

```
gitsync/
├── agent/              # Agent定义
│   └── 项目经理Agent.md
├── skill/              # 施工手册
│   └── 使用说明.md
├── goat/               # 项目目标
│   └── 项目的目标.md
├── src/                # 源代码
│   └── gitsync.py      # 主程序（v2.0）
├── test/               # 测试文件
├── log/                # 操作日志
├── .gitsyncrc           # 团队配置示例
├── CONTRIBUTING.md      # 团队贡献规范
├── .gitignore           # Git忽略规则
├── gitsync.bat          # Windows入口
├── gitsync.ps1          # PowerShell入口
├── setup.bat            # 一键安装
└── README.md            # 用户使用说明
```

## 核心命令

```bash
# 安装
setup.bat

# === 团队命令（v2.0） ===
gitsync sync                     # 完整团队同步
gitsync sync -m "feat: 功能名"    # 自定义提交信息
gitsync clone <url>              # 加入团队项目
gitsync status                   # 团队状态面板
gitsync share                    # 分享给队友

# === 配置命令 ===
gitsync team init                # 创建 .gitsyncrc
gitsync team info                # 查看团队配置
gitsync team onboard <url>       # 新人加盟
gitsync gitignore                # 生成/更新 .gitignore（按项目类型，支持 FPGA/Vivado）

# === 基础命令（v1.0 保留） ===
gitsync init ./项目 --team        # 创建团队仓库
gitsync register ./仓库           # 注册已有仓库
gitsync watch                    # 自动监护（已升级分支感知）
gitsync list                     # 查看注册列表（含团队信息）
```

## 工作流程

```
用户输入命令
    ↓
gitsync CLI 解析参数
    ↓
┌─ sync：   fetch → pull --ff-only → add → commit → push（当前分支）
├─ clone：  git clone → 读取 .gitsyncrc → 注册 → 运行 setup
├─ status： 分支 + 远程 + 变更 + 团队动态
├─ share：  生成分享URL + 指引
├─ watch：  fetch → pull → add → commit → push（遍历注册列表）
└─ init：   git init → GitHub仓库 → 推送 → [可选] .gitsyncrc
    ↓
输出操作结果
    ↓
写日志 (log/)
```

## 依赖
- Python 3.6+
- Git（已安装且配置好）
- GitHub Token（用于 init 命令创建仓库）

## 核心原则
1. **零Git知识可用** — 所有git操作由工具封装
2. **团队友好** — .gitsyncrc 共享规范，clone 一键上手
3. **保护主干** — 推送到受保护分支时给出警告
4. **冲突可处理** — 检测冲突并给出清晰的解决步骤
5. **每一步写日志** — 记录操作内容和结果
6. **FPGA 友好** — 自动识别 Verilog/VHDL/Vivado 工程，生成合适的 .gitignore 与上手提示
