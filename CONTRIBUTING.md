# 贡献指南 — gitsync

## 欢迎！

感谢你对 gitsync 的贡献！本文档帮助你了解如何参与开发。

## 团队协作流程

### 1. 加入项目

```bash
# 如果你还没有 gitsync
cd gitsync && setup.bat

# 克隆项目
gitsync clone https://github.com/wdbls/gitsync.git
# 或手动：
git clone https://github.com/wdbls/gitsync.git
cd gitsync
gitsync register .
```

### 2. 开发流程

```bash
# ① 同步最新代码
gitsync sync

# ② 创建功能分支
git checkout -b feature/你的功能

# ③ 开发 + 频繁提交
# ... 写代码 ...
gitsync sync -m "feat: 完成XXX功能"

# ④ 推送到远程
gitsync sync

# ⑤ 去 GitHub 创建 Pull Request
# ⑥ 等待 Code Review
# ⑦ 合并后删除分支
git checkout main
gitsync sync
git branch -d feature/你的功能
```

## 提交规范

本项目使用 **Conventional Commits**：

```
feat: 新功能
fix: 修复Bug
docs: 文档更新
refactor: 代码重构
test: 测试相关
chore: 构建/工具相关
```

示例：
```
feat: 添加 gitsync sync 命令
fix: 修复 Token 为空时的崩溃
docs: 更新 README 团队版文档
refactor: 提取 git 操作为独立函数
```

## 分支命名

```
feature/<描述>    新功能
fix/<描述>        修复Bug
docs/<描述>       文档改动
refactor/<描述>   代码重构
release/<版本>    发布准备
```

## 代码风格

- Python 3.6+ 标准库优先
- 函数上方需要 docstring
- 用户可见的字符串用中文
- 函数名和变量名用英文 snake_case
- 保持与现有代码风格一致

## 测试

目前项目采用手动测试，请在提交前验证：

```bash
# 语法检查
py -3 -c "import py_compile; py_compile.compile('src/gitsync.py', doraise=True)"

# 帮助信息
py -3 src/gitsync.py --help

# 团队命令
py -3 src/gitsync.py status
py -3 src/gitsync.py share

# 模拟团队场景
mkdir test_team && cd test_team
git init -b main
echo "test" > README.md
git add . && git commit -m "init"
gitsync team init
gitsync status
cd .. && rm -rf test_team
```

## Pull Request 流程

1. Fork 项目
2. 创建你的功能分支 (`git checkout -b feature/amazing-feature`)
3. 提交你的改动 (`gitsync sync -m "feat: 添加amazing功能"`)
4. 推送到分支 (`gitsync sync`)
5. 在 GitHub 上创建 Pull Request
6. 在 PR 描述中说明：
   - 改了什么
   - 为什么改
   - 如何测试

## 行为准则

- 友善、尊重地对待每一位贡献者
- PR Review 时给出建设性意见
- 帮助新人熟悉项目

---

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude <noreply@anthropic.com>
