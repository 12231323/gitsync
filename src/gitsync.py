#!/usr/bin/env python3
"""
gitsync v2.0 — 团队协作版
===========================

两条命令就能把单人仓库升级为团队协作：
  1. gitsync sync        — 一键拉取+提交+推送（分支感知）
  2. gitsync clone <url> — 新人一条命令上手

还有：
  gitsync team init         — 初始化团队配置（生成 .gitsyncrc）
  gitsync status            — 查看团队状态面板
  gitsync share             — 生成分享指引

单人功能（保留）：
  gitsync init <folder>     — 文件夹一键变成GitHub仓库
  gitsync watch [path]      — 自动监护（已升级为分支感知）
  gitsync register <path>   — 注册仓库
  gitsync list              — 查看已注册仓库

依赖：Python 3.6+（全部使用标准库，无需pip安装额外包）
"""

import argparse
import fnmatch
import json
import os
import subprocess
import sys
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime
from pathlib import Path

# ============================================================
# Windows 中文支持
# ============================================================

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace', line_buffering=True)
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace', line_buffering=True)


# ============================================================
# 配置路径
# ============================================================

CONFIG_DIR = Path.home() / ".gitsync"
CONFIG_FILE = CONFIG_DIR / "config.json"
PROJECT_CONFIG_FILE = ".gitsyncrc"  # 放在仓库根目录，可以提交到 git

# ============================================================
# 彩色输出
# ============================================================

def _color(code, text):
    if sys.platform == "win32":
        os.system("")
    return f"\033[{code}m{text}\033[0m"

def blue(text):    return _color("34", text)
def green(text):   return _color("32", text)
def yellow(text):  return _color("33", text)
def red(text):     return _color("31", text)
def bold(text):    return _color("1", text)
def dim(text):     return _color("2", text)
def cyan(text):    return _color("36", text)

def print_step(step, message):
    print(f"  [{blue(step)}] {message}")

def print_ok(message):
    print(f"  {green('✓')} {message}")

def print_warn(message):
    print(f"  {yellow('!')} {message}")

def print_err(message):
    print(f"  {red('✗')} {message}")

def print_wait(message):
    print(f"  {blue('⟳')} {message}... ", end="", flush=True)

def print_done():
    print(green("完成"))

def print_fail():
    print(red("失败"))

def print_team_header(title):
    """打印团队风格的分隔标题"""
    print(f"\n  {bold(title)}")
    print(f"  {dim('─' * 50)}")


# ============================================================
# 计时器
# ============================================================

import time as _time

class Timer:
    def __init__(self):
        self.start = _time.time()
        self.last = self.start

    def step(self, label=""):
        now = _time.time()
        elapsed = now - self.last
        total = now - self.start
        self.last = now
        if label:
            print(f"    ⏱ {label}: {elapsed:.1f}s（总计 {total:.1f}s）")
        return elapsed

    def total(self):
        return _time.time() - self.start


# ============================================================
# 配置管理
# ============================================================

def load_config():
    """加载 ~/.gitsync/config.json"""
    if not CONFIG_FILE.exists():
        return {"repos": [], "team_projects": []}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
            # 确保新字段有默认值
            config.setdefault("repos", [])
            config.setdefault("team_projects", [])
            return config
    except (json.JSONDecodeError, OSError):
        return {"repos": [], "team_projects": []}

def save_config(config):
    """保存配置到 ~/.gitsync/config.json"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    print_ok("配置已保存")


def load_project_config(repo_path):
    """
    加载仓库根目录的 .gitsyncrc（如果存在）。
    返回 dict，不存在时返回空 dict。
    """
    rc_file = Path(repo_path) / PROJECT_CONFIG_FILE
    if not rc_file.exists():
        return {}
    try:
        with open(rc_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}

def save_project_config(repo_path, config):
    """保存 .gitsyncrc 到仓库根目录"""
    rc_file = Path(repo_path) / PROJECT_CONFIG_FILE
    with open(rc_file, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    print_ok(f"团队配置已保存: {rc_file.name}")


def get_protected_branches(project_config):
    """从项目配置中提取受保护分支列表"""
    rules = project_config.get("rules", {})
    return rules.get("protect_branches", ["main", "master"])


def is_branch_protected(branch, protected_list):
    """检查分支是否在保护列表中（支持通配符如 release/*）"""
    if not branch or not protected_list:
        return False
    for pattern in protected_list:
        if fnmatch.fnmatch(branch, pattern):
            return True
    return False


def get_commit_template(project_config):
    """从项目配置中提取提交信息模板"""
    rules = project_config.get("rules", {})
    style = rules.get("commit_style", "conventional")
    template = rules.get("commit_template", "")
    if not template:
        if style == "conventional":
            template = "{type}: {message}"
        else:
            template = "{message}"
    return template, style


# ============================================================
# .gitignore 模板库（支持 FPGA / Vivado）
# ============================================================

# 项目类型检测时跳过这些生成目录，避免误判 + 提速
_SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    # FPGA / EDA 生成目录
    ".cache", ".runs", ".gen", ".sim", ".ip_user_files", ".hw",
    ".Xil", ".xil", "xsim.dir",
}

# 各项目类型对应的 .gitignore 内容
_FPGA_SIM = """\
# 仿真波形与日志（通常很大，勿提交）
*.vcd
*.fsdb
*.fsdb.*
*.fst
*.ghw
*.wlf
*.vstf
*.sdf
*.sdf.gz
transcript

# 仿真器工作目录
work/
simv*
csrc/
DVEfiles/
ucli.key
verdiLog/
*.daidir/
"""

_FPGA_BUILD = """\
# 固件 / 软件编译产物
build/
*.o
*.obj
*.a
*.lib
*.elf
*.hex
*.bin

# Python 脚本
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
"""

_FPGA_VIVADO = """\
# Vivado 生成目录（可重新生成，勿提交）
*.cache/
*.hw/
*.ip_user_files/
*.runs/
*.gen/
*.sim/
*.Xil/
.xil/
*.jou
*.log
*.str
webtalk*.jou
webtalk*.log
*.bit
*.ltx

# Vivado 仿真
xsim.dir/
xvlog.*
xvhdl.*
xelab.*
xsim.*
"""

GITIGNORE_TEMPLATES = {
    "generic": """\
# ---- 通用 (gitsync 模板) ----
*.log
*.tmp
.DS_Store
Thumbs.db
""",
    "python": """\
# ---- Python (gitsync 模板) ----
__pycache__/
*.py[cod]
*$py.class
*.egg-info/
.eggs/
build/
dist/
.venv/
venv/
env/
.pytest_cache/
.mypy_cache/
.coverage
htmlcov/
*.log
""",
    "node": """\
# ---- Node.js (gitsync 模板) ----
node_modules/
dist/
build/
*.log
.env
.env.*
npm-debug.log*
yarn-debug.log*
yarn-error.log*
""",
    "java": """\
# ---- Java (gitsync 模板) ----
target/
*.class
*.jar
*.war
.gradle/
build/
.idea/
*.iml
""",
    "c": """\
# ---- C / C++ (gitsync 模板) ----
build/
cmake-build-*/
*.o
*.obj
*.a
*.lib
*.so
*.dll
*.exe
*.out
""",
    "csharp": """\
# ---- C# (gitsync 模板) ----
bin/
obj/
*.user
.vs/
""",
    "fpga": """\
# ---- FPGA / RTL (gitsync 模板) ----
""" + _FPGA_SIM + "\n" + _FPGA_BUILD,
    "fpga-vivado": """\
# ---- FPGA + Vivado (gitsync 模板) ----
""" + _FPGA_VIVADO + "\n" + _FPGA_SIM + "\n" + _FPGA_BUILD,
}

TEMPLATE_LABELS = {
    "generic": "通用",
    "python": "Python",
    "node": "Node.js",
    "java": "Java",
    "c": "C / C++",
    "csharp": "C#",
    "fpga": "FPGA / RTL（Verilog·VHDL·仿真·C·Python）",
    "fpga-vivado": "FPGA + Vivado（Xilinx 工程）",
}


def get_gitignore_template(name):
    """根据模板名返回 .gitignore 内容；未知模板回退到通用模板。"""
    return GITIGNORE_TEMPLATES.get(name, GITIGNORE_TEMPLATES["generic"])


def write_gitignore(folder, template_name):
    """
    按模板生成 / 合并 .gitignore。

    - 文件不存在：直接创建并写入模板内容。
    - 文件已存在：把模板中缺失的条目追加进去（不重复、不覆盖已有内容）。

    返回 (created: bool, added: int, new_lines: [str])
    """
    folder = Path(folder)
    gitignore_path = folder / ".gitignore"
    template = get_gitignore_template(template_name)

    if not gitignore_path.exists():
        content = (
            "# 本文件由 gitsync 根据项目类型自动生成\n"
            "# 运行 gitsync gitignore --list 查看所有模板\n"
            "# 可自行增删条目\n\n"
            + template
        )
        gitignore_path.write_text(content, encoding="utf-8")
        return (True, len(template.splitlines()), template.splitlines())

    existing = gitignore_path.read_text(encoding="utf-8")
    existing_patterns = set()
    for line in existing.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            existing_patterns.add(s)

    new_lines = []
    for line in template.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and s not in existing_patterns:
            new_lines.append(s)
            existing_patterns.add(s)

    if not new_lines:
        return (False, 0, [])

    block = "\n# ---- 追加的模板条目（gitsync: %s）----\n" % template_name
    block += "\n".join(new_lines) + "\n"
    if existing and not existing.endswith("\n"):
        existing += "\n"
    gitignore_path.write_text(existing + block, encoding="utf-8")
    return (False, len(new_lines), new_lines)


# ============================================================
# Git 底层操作
# ============================================================

def check_git():
    """检查系统中git是否可用"""
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def run_git(path, args, check=True, timeout=120, env=None):
    """在指定目录执行git命令。返回 CompletedProcess。"""
    cmd = ["git"] + args
    # 构建环境变量：防止凭证管理器挂起、跳过SSL验证问题
    run_env = os.environ.copy()
    run_env.setdefault("GIT_TERMINAL_PROMPT", "0")   # 禁止交互式凭证提示
    run_env.pop("GIT_ASKPASS", None)                   # 清除可能挂起的 askpass
    if env:
        run_env.update(env)
    try:
        result = subprocess.run(
            cmd,
            cwd=str(path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=run_env
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Git命令超时: {' '.join(cmd)}")
    except FileNotFoundError:
        raise RuntimeError("Git未安装或不在PATH中")

    if check and result.returncode != 0:
        err_msg = result.stderr.strip() if result.stderr.strip() else "未知错误"
        raise RuntimeError(f"Git命令失败: {' '.join(cmd)}\n  错误: {err_msg}")
    return result

def is_git_repo(path):
    """检查路径是否是一个有效的git仓库"""
    try:
        result = run_git(path, ["rev-parse", "--git-dir"], check=False)
        return result.returncode == 0
    except Exception:
        return False

def get_current_branch(path):
    """获取当前分支名，如果处于 detached HEAD 则返回 None"""
    try:
        result = run_git(path, ["branch", "--show-current"], check=False)
        branch = result.stdout.strip()
        return branch if branch else None
    except Exception:
        return None

def get_remote_status(path, skip_fetch=False):
    """
    获取本地相对于远程的状态。
    返回 (ahead, behind) — 领先和落后的提交数。
    无远程或无跟踪分支时返回 (0, 0)。

    skip_fetch=True：跳过 fetch（调用者已经 fetch 过时使用，避免重复拉取）
    """
    try:
        branch = get_current_branch(path)
        if not branch:
            return (0, 0)

        if not skip_fetch:
            # 先 fetch（静默），超时从 30s 提升到 120s
            run_git(path, ["fetch", "origin", "--quiet"], check=False, timeout=120)

        # 检查 ahead/behind
        result = run_git(
            path,
            ["rev-list", "--left-right", "--count", f"origin/{branch}...HEAD"],
            check=False
        )
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split()
            if len(parts) == 2:
                behind = int(parts[0])
                ahead = int(parts[1])
                return (ahead, behind)
    except Exception:
        pass
    return (0, 0)

def get_uncommitted_changes(path):
    """获取仓库中未提交的变更列表。返回 [(状态码, 文件路径), ...]"""
    result = run_git(path, ["status", "--porcelain"])
    lines = result.stdout.strip().split("\n")
    changes = []
    for line in lines:
        line = line.strip()
        if line:
            status = line[:2].strip()
            filepath = line[2:].strip()
            changes.append((status, filepath))
    return changes

def has_remote(path):
    """检查仓库是否配置了远程"""
    result = run_git(path, ["remote", "-v"], check=False)
    return bool(result.stdout.strip())

def get_remote_url(path):
    """获取 origin 的 URL"""
    result = run_git(path, ["remote", "get-url", "origin"], check=False)
    if result.returncode == 0:
        return result.stdout.strip()
    return None

def fetch_and_pull(path):
    """
    团队协作核心：先 fetch 再 pull（fast-forward only）。
    返回 (success: bool, message: str, had_conflict: bool)

    注意：fetch 失败不会中断流程，只给出警告 — 本地提交和推送仍可继续。
    """
    if not has_remote(path):
        return (True, "无远程仓库，跳过拉取", False)

    branch = get_current_branch(path)
    if not branch:
        return (False, "无法检测当前分支（可能处于 detached HEAD 状态）", False)

    # Step 1: fetch（超时 180s，应对慢网络；失败不中断，只警告）
    _t0 = _time.time()
    try:
        fetch_result = run_git(path, ["fetch", "origin", "--quiet"], check=False, timeout=180)
        _elapsed = _time.time() - _t0
    except RuntimeError as e:
        _elapsed = _time.time() - _t0
        err_str = str(e)
        if "超时" in err_str:
            print_warn(f"连接远程仓库超时（{_elapsed:.0f}秒），跳过同步远程")
            print(f"     {yellow('→')} 网络较慢或 GitHub 不可达，将继续本地提交流程")
            print(f"     {yellow('→')} 网络恢复后重新运行 {blue('gitsync sync')} 即可同步")
            return (True, "远程同步跳过（网络超时）", False)
        print_warn(f"无法连接远程仓库（{_elapsed:.0f}秒），跳过同步远程")
        print(f"     {yellow('→')} 错误: {err_str[:120]}")
        return (True, "远程同步跳过（网络问题）", False)

    if fetch_result.returncode != 0:
        stderr = fetch_result.stderr.strip()
        # 常见错误诊断
        if "could not resolve host" in stderr.lower():
            print_warn("无法解析 GitHub 域名（DNS），跳过同步远程")
            return (True, "远程同步跳过（DNS 问题）", False)
        if "Connection refused" in stderr.lower() or "Connection timed out" in stderr.lower():
            print_warn("无法连接 GitHub，跳过同步远程")
            return (True, "远程同步跳过（网络问题）", False)
        if "Permission denied" in stderr or "Authentication failed" in stderr:
            return (False, f"远程仓库认证失败: {stderr[:100]}", False)
        print_warn(f"fetch 失败: {stderr[:100]}")
        return (True, "远程同步跳过（fetch 失败）", False)

    # Step 2: 检查是否落后
    behind_result = run_git(
        path,
        ["rev-list", "--count", f"HEAD..origin/{branch}"],
        check=False
    )
    behind_count = 0
    if behind_result.returncode == 0 and behind_result.stdout.strip():
        try:
            behind_count = int(behind_result.stdout.strip())
        except ValueError:
            pass

    if behind_count == 0:
        return (True, "已是最新", False)

    # Step 3: 尝试 fast-forward pull
    pull_result = run_git(
        path,
        ["pull", "--ff-only", "origin", branch],
        check=False,
        timeout=180
    )

    if pull_result.returncode == 0:
        return (True, f"已拉取 {behind_count} 个远程提交", False)
    else:
        stderr = pull_result.stderr.strip()
        if "Not possible to fast-forward" in stderr or "Aborting" in stderr:
            return (False,
                f"无法快进合并！本地和远程分支已分叉。\n"
                f"  {yellow('→')} 请手动解决：git pull origin {branch}（可能需要处理冲突）", True)
        print_warn(f"拉取失败: {stderr[:150]}")
        return (True, "远程拉取跳过，继续本地流程", False)


def push_current_branch(path):
    """推送当前分支到 origin。返回 (success, message)"""
    branch = get_current_branch(path)
    if not branch:
        return (False, "无法检测当前分支")

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.pop("GIT_ASKPASS", None)
    env["GIT_SSL_NO_VERIFY"] = "1"

    try:
        result = subprocess.run(
            ["git", "-c", "credential.helper=", "push", "-u", "origin", branch],
            cwd=str(path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            env=env
        )
    except subprocess.TimeoutExpired:
        return (False, "推送超时（300秒）。可能是文件过大或网络太慢，建议稍后重试。")

    if result.returncode == 0:
        return (True, result.stdout.strip())
    else:
        err = result.stderr.strip()[:200]
        # 常见错误诊断
        if "non-fast-forward" in err.lower():
            return (False, "推送被拒绝：远程有新提交。请先运行 gitsync sync 拉取最新代码")
        if "403" in err or "401" in err:
            return (False, f"认证失败：请检查 GitHub Token\n  → $env:GITHUB_TOKEN='your_token'")
        return (False, err)


def get_recent_commits(path, count=5):
    """获取最近的提交记录。返回 [(hash, author, message, date), ...]"""
    try:
        result = run_git(
            path,
            ["log", f"-{count}", "--format=%h|%an|%s|%ar"],
            check=False
        )
        commits = []
        for line in result.stdout.strip().split("\n"):
            line = line.strip()
            if not line:
                continue
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append({
                    "hash": parts[0],
                    "author": parts[1],
                    "message": parts[2],
                    "date": parts[3]
                })
        return commits
    except Exception:
        return []


# ============================================================
# GitHub API 操作
# ============================================================

def resolve_token(args):
    """
    获取GitHub Token，优先级：
    1. 命令行 --token 参数
    2. GITHUB_TOKEN 环境变量
    3. 配置文件 ~/.gitsync/config.json
    4. gh CLI 的 auth token
    """
    if getattr(args, "token", None):
        return args.token

    env_token = os.environ.get("GITHUB_TOKEN")
    if env_token:
        return env_token

    config = load_config()
    saved_token = config.get("github_token")
    if saved_token:
        return saved_token

    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True, text=True, encoding="utf-8",
            timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return None

def github_api_get(token, endpoint):
    """GitHub GET 请求"""
    url = f"https://api.github.com{endpoint}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "gitsync/2.0",
            "Accept": "application/vnd.github.v3+json"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        raise RuntimeError(f"GitHub API请求失败 (HTTP {e.code}): {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接GitHub: {e.reason}")

def github_api_post(token, endpoint, data):
    """GitHub POST 请求"""
    url = f"https://api.github.com{endpoint}"
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "gitsync/2.0",
            "Accept": "application/vnd.github.v3+json",
            "Content-Type": "application/json"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        raise RuntimeError(f"GitHub API请求失败 (HTTP {e.code}): {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接GitHub: {e.reason}")

def github_api_put(token, endpoint, data=None):
    """GitHub PUT 请求"""
    url = f"https://api.github.com{endpoint}"
    body = json.dumps(data).encode("utf-8") if data else None
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "gitsync/2.0",
            "Accept": "application/vnd.github.v3+json",
            "Content-Type": "application/json"
        } if data else {
            "Authorization": f"token {token}",
            "User-Agent": "gitsync/2.0",
            "Accept": "application/vnd.github.v3+json"
        },
        method="PUT"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8")
        raise RuntimeError(f"GitHub API请求失败 (HTTP {e.code}): {body_text}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接GitHub: {e.reason}")

def github_api_delete(token, endpoint):
    """GitHub DELETE 请求"""
    url = f"https://api.github.com{endpoint}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "gitsync/2.0",
            "Accept": "application/vnd.github.v3+json"
        },
        method="DELETE"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8")
        raise RuntimeError(f"GitHub API请求失败 (HTTP {e.code}): {body_text}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接GitHub: {e.reason}")


def parse_github_url(remote_url):
    """
    从 GitHub remote URL 中提取 owner 和 repo 名。
    支持 HTTPS 和 SSH 格式：
      https://github.com/owner/repo.git  → (owner, repo)
      git@github.com:owner/repo.git      → (owner, repo)
    """
    if not remote_url:
        return None, None
    url = remote_url.rstrip("/").rstrip(".git")
    # HTTPS 格式
    if "github.com/" in url:
        parts = url.split("github.com/")[-1]
        parts = parts.split("/")
        if len(parts) >= 2:
            return parts[0], parts[1]
    # SSH 格式: git@github.com:owner/repo
    if "github.com:" in url:
        parts = url.split("github.com:")[-1]
        parts = parts.split("/")
        if len(parts) >= 2:
            return parts[0], parts[1]
    return None, None


def add_collaborator(token, owner, repo, username, permission="push"):
    """
    通过 GitHub API 邀请协作者。
    permission: "pull" (只读), "push" (读写), "admin" (管理员)
    返回邀请状态和 URL。
    """
    endpoint = f"/repos/{owner}/{repo}/collaborators/{username}"
    data = {"permission": permission}
    try:
        result = github_api_put(token, endpoint, data)
        invited = result.get("invitee") or result.get("html_url")
        if invited:
            return (True, f"已向 {username} 发送邀请（{permission} 权限）")
        # 201 = 已添加, 204 = 已是协作者
        return (True, f"{username} 已是仓库协作者（{permission} 权限）")
    except RuntimeError as e:
        err_str = str(e)
        if "404" in err_str:
            return (False, f"用户 {username} 不存在，请确认 GitHub 用户名是否正确")
        if "422" in err_str:
            return (False, f"无法邀请 {username}，可能已经是协作者或仓库已达上限")
        return (False, f"邀请失败: {err_str[:150]}")


def create_deploy_key(token, owner, repo, title="gitsync-deploy-key", read_only=True):
    """
    为仓库创建只读部署密钥（SSH key pair）。
    返回 (success, public_key, private_key, message)。
    """
    # Step 1: 生成 SSH 密钥对
    key_dir = CONFIG_DIR / "deploy_keys"
    key_dir.mkdir(parents=True, exist_ok=True)
    key_name = f"gitsync_{repo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    key_path = key_dir / key_name
    pub_key_path = key_dir / f"{key_name}.pub"

    try:
        result = subprocess.run(
            ["ssh-keygen", "-t", "ed25519", "-f", str(key_path),
             "-N", "", "-C", f"gitsync-deploy-{repo}", "-q"],
            capture_output=True, text=True, timeout=30
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        # ssh-keygen 不可用，尝试 RSA
        try:
            result = subprocess.run(
                ["ssh-keygen", "-t", "rsa", "-b", "4096", "-f", str(key_path),
                 "-N", "", "-C", f"gitsync-deploy-{repo}", "-q"],
                capture_output=True, text=True, timeout=30
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return (False, None, None,
                    "无法生成 SSH 密钥（ssh-keygen 不可用）。\n"
                    f"  {yellow('→')} 请手动添加协作者：gitsync team add-member <GitHub用户名>")

    if result.returncode != 0:
        return (False, None, None,
                f"SSH 密钥生成失败: {result.stderr.strip()[:100]}")

    # Step 2: 读取公钥
    try:
        public_key = pub_key_path.read_text(encoding="utf-8").strip()
        private_key = key_path.read_text(encoding="utf-8")
    except OSError as e:
        return (False, None, None, f"读取密钥文件失败: {e}")

    # Step 3: 注册为 GitHub deploy key
    endpoint = f"/repos/{owner}/{repo}/keys"
    data = {
        "title": f"{title}-{datetime.now().strftime('%Y%m%d%H%M')}",
        "key": public_key,
        "read_only": read_only
    }
    try:
        api_result = github_api_post(token, endpoint, data)
        key_id = api_result.get("id")
        return (True, public_key, private_key,
                f"部署密钥已创建（ID: {key_id}，{'只读' if read_only else '读写'}）")
    except RuntimeError as e:
        # 清理失败的密钥文件
        try:
            key_path.unlink(missing_ok=True)
            pub_key_path.unlink(missing_ok=True)
        except Exception:
            pass
        err_str = str(e)
        if "key is already in use" in err_str.lower():
            return (False, None, None, "该公钥已在此仓库中使用")
        if "Validation Failed" in err_str:
            return (False, None, None, f"密钥格式无效: {err_str[:150]}")
        return (False, None, None, f"注册部署密钥失败: {err_str[:150]}")


def get_github_username(token):
    """获取当前GitHub用户名"""
    data = github_api_get(token, "/user")
    return data.get("login")

def create_github_repo(token, repo_name, private=True):
    """在GitHub上创建仓库。返回 (https_clone_url, ssh_clone_url)"""
    data = {
        "name": repo_name,
        "private": private,
        "auto_init": False,
        "description": f"由 gitsync 创建 — {datetime.now().strftime('%Y-%m-%d')}"
    }
    result = github_api_post(token, "/user/repos", data)
    return result.get("clone_url"), result.get("ssh_url")


# ============================================================
# 功能：gitsync init — 文件夹一键上仓（团队增强版）
# ============================================================

def cmd_init(args):
    """把普通文件夹变成GitHub仓库并完成首次推送"""
    timer = Timer()
    folder = Path(args.path).resolve()

    print(f"\n{'=' * 50}")
    print(f"  {bold('gitsync init')} — 文件夹一键上仓")
    print(f"  目标: {folder}")
    tag = yellow("私有") if not args.public else green("公开")
    print(f"  类型: {tag}仓库")
    if args.team:
        print(f"  模式: {cyan('团队协作')}（将创建 .gitsyncrc）")
    print(f"{'=' * 50}\n")

    # 确认
    confirm = input(f"  将以上配置推送到GitHub，确认？(Y/n): ")
    if confirm.lower() not in ("", "y", "yes"):
        print(yellow("  已取消"))
        return

    # Step 1: 检查环境
    print_step("1/6", "检查环境...")
    if not check_git():
        print_err("未检测到Git，请先安装: https://git-scm.com/downloads")
        sys.exit(1)
    print_ok("Git 已就绪")

    # 检测项目类型（用于 .gitignore 模板）
    detected_type = _detect_project_type(folder)

    # Step 2: git init
    print_step("2/6", "初始化Git仓库...")
    if is_git_repo(folder):
        print_warn("已经是Git仓库，跳过初始化")
    else:
        run_git(folder, ["init", "-b", "main"])
        print_ok("git init 完成")

    # 按项目类型生成 .gitignore（必须在 git add 之前）
    _gi_created, _gi_added, _ = write_gitignore(folder, detected_type)
    if _gi_created:
        print_ok(f".gitignore 已生成（项目类型: {cyan(detected_type)}）")
    elif _gi_added:
        print_ok(f".gitignore 已补充 {_gi_added} 条条目（项目类型: {cyan(detected_type)}）")

    # Step 3: add + commit
    print_step("3/6", "添加文件并提交...")
    run_git(folder, ["add", "."])
    status = run_git(folder, ["status", "--porcelain"])
    lines = [l for l in status.stdout.strip().split("\n") if l.strip()]

    if not lines:
        has_commits = run_git(folder, ["rev-parse", "HEAD"], check=False).returncode == 0
        if not has_commits:
            print_warn("文件夹中没有文件，将创建 .gitkeep 占位文件")
            (folder / ".gitkeep").write_text("")
            run_git(folder, ["add", ".gitkeep"])
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
            run_git(folder, ["commit", "--no-gpg-sign", "-m", f"🎉 gitsync 初始化: {timestamp}"])
            print_ok("已创建初始提交")
        else:
            print_warn("没有文件需要提交")
    else:
        # 大文件检测（>50MB）
        large_files = []
        for line in lines:
            filepath = line[2:].strip()
            fp = folder / filepath
            if fp.exists() and fp.is_file():
                size_mb = fp.stat().st_size / (1024 * 1024)
                if size_mb > 50:
                    large_files.append((filepath, size_mb))

        if large_files:
            print_warn(f"发现 {len(large_files)} 个超大文件（>50MB）：")
            for fp, sz in large_files[:5]:
                print(f"      ⚠ {fp} ({sz:.0f}MB)")
            if len(large_files) > 5:
                print(f"      ... 还有 {len(large_files) - 5} 个")

            exts = set()
            for fp, _ in large_files:
                ext = Path(fp).suffix
                if ext:
                    exts.add(ext)

            action = input(f"  自动跳过这些大文件（加入 .gitignore）？(Y/n): ")
            if action.lower() in ("", "y", "yes"):
                gitignore_path = folder / ".gitignore"
                existing = gitignore_path.read_text(encoding="utf-8") if gitignore_path.exists() else ""
                added = []
                for ext in sorted(exts):
                    pattern = f"*{ext}"
                    if pattern not in existing:
                        added.append(pattern)
                if added:
                    with open(gitignore_path, "a", encoding="utf-8") as f:
                        f.write("\n# 自动屏蔽的大文件类型（gitsync）\n")
                        for p in added:
                            f.write(p + "\n")
                    print_ok(f"已将 {len(added)} 种文件类型加入 .gitignore")

                run_git(folder, ["reset", "HEAD"], check=False)
                run_git(folder, ["add", "."])
                status = run_git(folder, ["status", "--porcelain"])
                lines = [l for l in status.stdout.strip().split("\n") if l.strip()]
                print_ok(f"大文件已排除，剩余 {len(lines)} 个文件待提交")
            else:
                print(yellow("  已取消"))
                return

        if not lines:
            print_warn("所有文件都被屏蔽了，没有文件需提交")
            return

        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
        commit_msg = f"🎉 gitsync 初始化: {timestamp}"
        run_git(folder, ["commit", "--no-gpg-sign", "-m", commit_msg])
        print_ok(f"已提交 {len(lines)} 个文件")

    # Step 4: 连接GitHub
    print_step("4/6", "连接GitHub（约5-15秒）...")
    print_wait("正在解析Token")
    token = resolve_token(args)
    if not token:
        print_fail()
        print_err("未找到GitHub Token")
        print("  → 设置环境变量: $env:GITHUB_TOKEN='你的token'")
        print("  → 或传入参数:   gitsync init --token ghp_xxxxx")
        sys.exit(1)
    print_done()

    print_wait("正在验证Token并获取用户信息")
    try:
        username = get_github_username(token)
        print_done()
        print_ok(f"GitHub用户: {username}")
    except RuntimeError as e:
        print_fail()
        print_err(str(e))
        sys.exit(1)

    # 保存Token
    config = load_config()
    if not config.get("github_token"):
        config["github_token"] = token
        save_config(config)

    repo_name = args.name if args.name else folder.name

    # Step 5: 创建远程仓库
    print_step("5/6", f"在GitHub上创建仓库 [{repo_name}]（约5-10秒）...")
    print_wait("正在创建远程仓库")
    try:
        clone_url, _ = create_github_repo(token, repo_name, not args.public)
        print_done()
    except RuntimeError as e:
        if "422" in str(e):
            print_warn(f"GitHub仓库 '{repo_name}' 已存在，将直接推送")
            clone_url = f"https://github.com/{username}/{repo_name}.git"
            print_done()
        else:
            print_fail()
            print_err(str(e))
            sys.exit(1)

    # Step 6: 推送
    print_step("6/6", "推送到GitHub（约5-30秒）...")
    print_wait("正在推送")
    auth_url = clone_url.replace("https://", f"https://{token}@")
    run_git(folder, ["remote", "remove", "origin"], check=False)
    run_git(folder, ["remote", "add", "origin", auth_url])

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.pop("GIT_ASKPASS", None)
    env["GIT_SSL_NO_VERIFY"] = "1"
    try:
        push_result = subprocess.run(
            ["git", "-c", "credential.helper=", "push", "-u", "origin", "main"],
            cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=300, env=env
        )
    except subprocess.TimeoutExpired:
        print_fail()
        print_err("推送超时（300秒），可能是网络太慢或文件过大")
        sys.exit(1)
    if push_result.returncode != 0:
        try:
            push_result = subprocess.run(
                ["git", "-c", "credential.helper=", "push", "-u", "origin", "master"],
                cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300, env=env
            )
        except subprocess.TimeoutExpired:
            print_fail()
            print_err("推送超时（300秒），可能是网络太慢或文件过大")
            sys.exit(1)

    if push_result.returncode == 0:
        print_done()
        # 自动注册
        config = load_config()
        if str(folder) not in config["repos"]:
            config["repos"].append(str(folder))
            save_config(config)

        # ---- 团队模式：创建 .gitsyncrc ----
        if args.team:
            print_team_header("🧑‍🤝‍🧑 初始化团队配置")
            project_name = repo_name
            team_config = {
                "version": "2.0",
                "project": project_name,
                "description": args.team_desc if args.team_desc else f"{project_name} 项目",
                "team": [
                    {"name": username, "role": "maintainer"}
                ],
                "rules": {
                    "protect_branches": ["main", "master", "release/*"],
                    "commit_style": "conventional",
                    "commit_template": "{type}: {message}",
                    "pull_before_push": True,
                    "require_gpg_sign": False
                },
                "templates": {
                    "gitignore": detected_type
                },
                "onboarding": {
                    "setup_commands": [],
                    "getting_started": f"运行 gitsync sync 开始同步"
                }
            }

            # 自动检测依赖与 FPGA 上手提示
            team_config["onboarding"]["setup_commands"] = _detect_setup_commands(folder)
            _fpga_hint = _fpga_getting_started_hint(folder)
            if _fpga_hint:
                team_config["onboarding"]["getting_started"] = (
                    _fpga_hint + "\n" + team_config["onboarding"]["getting_started"]
                )

            save_project_config(folder, team_config)
            # 把 .gitsyncrc 也加入版本控制
            run_git(folder, ["add", PROJECT_CONFIG_FILE])
            run_git(folder, ["commit", "--no-gpg-sign", "-m", "🔧 chore: 添加 gitsync 团队配置"])
            # 推送 .gitsyncrc
            try:
                subprocess.run(
                    ["git", "-c", "credential.helper=", "push", "origin", "main"],
                    cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=300, env=env
                )
            except subprocess.TimeoutExpired:
                print_warn(".gitsyncrc 推送超时，可稍后手动推送")
            print_ok(".gitsyncrc 已推送到远程仓库")

        total_time = timer.total()
        print(f"\n  {green('✅ 大功告成！')}  总耗时: {total_time:.1f}s")
        print(f"  {green('─' * 45)}")
        print(f"  本地: {folder}")
        print(f"  远程: {green(clone_url)}")
        print(f"  {green('─' * 45)}")
        print(f"\n  接下来可以：")
        if args.team:
            print(f"    • {cyan('gitsync sync')}       团队同步（拉取→提交→推送）")
            print(f"    • {cyan('gitsync status')}     查看团队状态")
            print(f"    • {cyan('gitsync share')}      分享给队友")
        else:
            print(f"    • {blue('gitsync watch')}      自动扫描变更并推送")
        print(f"    • {blue('gitsync list')}       查看所有已注册仓库\n")
    else:
        print_fail()
        stderr = push_result.stderr or ""
        print_err(f"推送失败: {stderr[:200]}")
        # 智能诊断
        tips = _diagnose_push_error(stderr, folder)
        for t in tips:
            print(f"  {t}")
        print()


def _diagnose_push_error(stderr, folder):
    """诊断推送错误并给出修复建议"""
    tips = []
    if "504" in stderr or "timeout" in stderr.lower() or "Timed out" in stderr:
        tips.append("GitHub 服务器超时，通常是文件太大或网络不稳定")
        tips.append("  → 稍后重试: gitsync watch")
    elif "403" in stderr:
        tips.append("GitHub 拒绝访问，可能是 Token 权限不足")
        tips.append("  → 重新生成 Token，勾选 repo 权限")
    elif "401" in stderr or "Authentication" in stderr:
        tips.append("GitHub 认证失败，Token 无效或已过期")
        tips.append("  → 重新生成 Token: https://github.com/settings/tokens")
    elif "src refspec" in stderr and "match any" in stderr:
        tips.append("没有分支可以推送（仓库为空，没有提交记录）")
        tips.append("  → 检查 git log 是否有提交记录")
    elif "large files" in stderr.lower() or "GH001" in stderr:
        tips.append("仓库包含超过 GitHub 限制的文件（>100MB）")
        tips.append("  → 在 .gitignore 中添加大文件类型，然后重新 init")
    elif "SSL" in stderr or "certificate" in stderr:
        tips.append("SSL 证书问题，请运行修复命令：")
        tips.append("     git config --global http.sslBackend schannel")
    else:
        tips.append("可能是网络问题，稍后重试")
        tips.append("  → gitsync watch")
    return tips


def _detect_project_type(folder):
    """
    根据文件后缀 / 工程标记检测项目类型，返回 .gitignore 模板名。

    FPGA 工程优先判定：只要出现 RTL 或 EDA 工程标记（Vivado/Quartus），
    就返回 FPGA 模板（模板会同时涵盖 C / Python 等常见伴生文件），
    避免被顶层 Python / C 脚本误判成纯软件工程。
    """
    folder = Path(folder)
    ext_counts = {}
    fpga_markers = {".v", ".sv", ".vh", ".vhd", ".xdc", ".bd", ".qpf", ".qsf", ".tcl"}
    has_vivado = False

    for root, dirs, files in os.walk(folder):
        # 跳过生成目录，避免误判 + 提速
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for f in files:
            ext = Path(f).suffix.lower()
            if ext == ".xpr":
                has_vivado = True
            if ext:
                ext_counts[ext] = ext_counts.get(ext, 0) + 1

    # 优先：Vivado 工程
    if has_vivado:
        return "fpga-vivado"
    # FPGA / RTL 工程（Verilog / VHDL / Quartus / Tcl 脚本等）
    if any(e in fpga_markers for e in ext_counts):
        return "fpga"

    # 按常见程度排序
    top_exts = sorted(ext_counts.items(), key=lambda x: -x[1])
    top_set = {e for e, _ in top_exts[:5]}

    if ".py" in top_set:
        return "python"
    elif ".js" in top_set or ".ts" in top_set or ".jsx" in top_set:
        return "node"
    elif ".java" in top_set:
        return "java"
    elif ".c" in top_set or ".cpp" in top_set or ".h" in top_set:
        return "c"
    elif ".cs" in top_set:
        return "csharp"
    else:
        return "generic"


def _detect_setup_commands(p):
    """根据项目内容自动检测初始化命令，返回 list。"""
    p = Path(p)
    cmds = []
    if (p / "requirements.txt").exists():
        cmds.append("pip install -r requirements.txt")
    if (p / "package.json").exists():
        cmds.append("npm install")
    if (p / "CMakeLists.txt").exists():
        cmds.append("cmake -B build && cmake --build build")
    if (p / "Makefile").exists():
        cmds.append("make")
    return cmds


def _fpga_getting_started_hint(p):
    """若为 FPGA 工程，返回额外的上手提示；否则返回空串。"""
    p = Path(p)
    xpr = list(p.glob("*.xpr"))
    if xpr:
        return f"Vivado 工程：打开 {xpr[0].name} 或运行 vivado {xpr[0].name}"
    qpf = list(p.glob("*.qpf"))
    if qpf:
        return f"Quartus 工程：打开 {qpf[0].name}"
    return ""


def _list_gitignore_templates():
    """列出所有可用的 .gitignore 模板"""
    print_team_header("📐 可用的 .gitignore 模板")
    for name in GITIGNORE_TEMPLATES:
        label = TEMPLATE_LABELS.get(name, name)
        print(f"  {cyan(name)}  {label}")
    print()
    print(f"  用法:")
    print(f"    {blue('gitsync gitignore')}   # 自动检测类型并生成")
    print(f"    {blue('gitsync gitignore --template fpga-vivado')}  # 指定模板")
    print()


def cmd_gitignore(args):
    """根据项目类型生成 / 更新 .gitignore"""
    if getattr(args, "list", False):
        _list_gitignore_templates()
        return

    if args.path:
        target = str(Path(args.path).resolve())
    else:
        target = str(Path.cwd())

    p = Path(target)
    if not p.exists():
        print_err(f"路径不存在: {p}")
        sys.exit(1)

    template = args.template or _detect_project_type(p)

    print_team_header("📐 gitsync gitignore")
    print(f"  目标: {p}")
    print(f"  模板: {cyan(template)}（{TEMPLATE_LABELS.get(template, template)}）")
    print()

    created, added, new_lines = write_gitignore(p, template)
    if created:
        print_ok(f"已创建 .gitignore（{template} 模板）")
    elif added:
        print_ok(f"已向 .gitignore 追加 {added} 条条目")
        for line in new_lines:
            print(f"    + {dim(line)}")
    else:
        print_warn(".gitignore 已包含该模板的全部条目，无需更新")
    print()


# ============================================================
# gitsync register — 注册仓库
# ============================================================

def cmd_register(args):
    folder = Path(args.path).resolve()

    if not folder.exists():
        print_err(f"路径不存在: {folder}")
        sys.exit(1)

    if not is_git_repo(folder):
        print_err(f"不是Git仓库: {folder}")
        print(f"  → 先用 {blue('gitsync init')} 把它变成仓库")
        sys.exit(1)

    config = load_config()
    path_str = str(folder)

    if path_str in config["repos"]:
        print_warn(f"已在监护列表中: {folder}")
    else:
        config["repos"].append(path_str)
        save_config(config)
        print_ok(f"仓库已注册监护")

    # 检查是否有 .gitsyncrc
    project_config = load_project_config(folder)
    print(f"\n  路径: {folder}")
    current_branch = get_current_branch(folder)
    print(f"  分支: {cyan(current_branch) if current_branch else dim('(detached)')}")

    if project_config:
        print(f"  团队: {green('已配置')} ({project_config.get('project', '')})")
        team = project_config.get("team", [])
        if team:
            members = ", ".join([m["name"] for m in team])
            print(f"  成员: {members}")
        getting_started = project_config.get("onboarding", {}).get("getting_started", "")
        if getting_started:
            print(f"  上手: {blue(getting_started)}")
    else:
        print(f"  团队: {dim('未配置')}（运行 {blue('gitsync team init')} 初始化）")

    print(f"  现在可以运行 {blue('gitsync watch')} 或 {blue('gitsync sync')} 了\n")


# ============================================================
# gitsync unregister — 移除注册
# ============================================================

def cmd_unregister(args):
    folder = Path(args.path).resolve()
    config = load_config()
    path_str = str(folder)

    if path_str not in config["repos"]:
        print_warn(f"该仓库不在监护列表中: {folder}")
        return

    confirm = input(f"  确认从监护列表移除 {folder}？(y/N): ")
    if confirm.lower() not in ("y", "yes"):
        print(yellow("  已取消"))
        return

    config["repos"].remove(path_str)
    save_config(config)
    print_ok(f"已从监护列表移除: {folder}")


# ============================================================
# gitsync list — 查看仓库列表（增强版）
# ============================================================

def cmd_list(args):
    config = load_config()
    repos = config.get("repos", [])

    print_team_header("📋 gitsync list — 仓库监护列表")

    if not repos:
        print_warn("还没有注册任何仓库")
        print(f"  → {blue('gitsync init <文件夹> --team')} 创建团队仓库")
        print(f"  → {blue('gitsync clone <url>')} 加入团队项目")
        print(f"  → {blue('gitsync register <路径>')} 注册已有仓库\n")
        return

    for i, repo in enumerate(repos, 1):
        p = Path(repo)
        exists = p.exists()
        git_ok = is_git_repo(p) if exists else False

        if exists and git_ok:
            branch = get_current_branch(p)
            remote = get_remote_url(p)
            project_config = load_project_config(p)

            badge = green("✓")
            branch_str = f"({cyan(branch)})" if branch else ""
            team_badge = green("👥") if project_config else dim("👤")

            print(f"  {i}. {team_badge} {repo} {branch_str}")
            if remote:
                # 去掉Token信息再显示
                safe_url = remote.replace("://", "://***@") if "://" not in remote else remote
                if "@" in safe_url:
                    safe_url = "https://" + safe_url.split("@")[-1]
                print(f"     {dim('→')} {dim(safe_url)}")
            if project_config:
                rules = project_config.get("rules", {})
                protected = rules.get("protect_branches", [])
                if protected:
                    print(f"     {yellow('🛡')} 保护分支: {', '.join(protected)}")
        elif exists and not git_ok:
            badge = yellow("⚠ 非仓库")
            print(f"  {i}. {badge} {repo}")
        else:
            badge = red("✗ 已删除")
            print(f"  {i}. {badge} {repo}")

    print(f"\n  共 {len(repos)} 个仓库")
    print(f"  {blue('gitsync sync')}    完整团队同步")
    print(f"  {blue('gitsync watch')}   快速自动监护")
    print(f"  {blue('gitsync status')}  查看团队状态\n")


# ============================================================
# gitsync watch — 自动监护（团队增强版）
# ============================================================

def cmd_watch(args):
    """
    扫描已注册仓库，自动提交并推送变更。
    v2.0: 分支感知、先pull再push、保护分支警告。
    """
    config = load_config()
    repos = config.get("repos", [])

    if args.path:
        target = str(Path(args.path).resolve())
        repos = [r for r in repos if r == target]
        if not repos:
            print_err(f"该仓库未注册监护: {args.path}")
            print(f"  → 先用 {blue('gitsync register')} 注册")
            sys.exit(1)

    if not repos:
        print_warn("还没有注册任何仓库")
        print(f"  → {blue('gitsync init <文件夹>')} 或 {blue('gitsync register <路径>')} 添加\n")
        return

    print(f"\n  {bold('gitsync watch')} — 仓库自动监护")
    print(f"  {dim('─' * 50)}")

    summary = {"ok": 0, "failed": 0, "total_changes": 0, "pushed": 0}

    for repo_path in repos:
        p = Path(repo_path)
        repo_name = p.name

        print(f"\n  📁 {bold(repo_name)}")
        print(f"     {p}")

        # ---- 检查仓库有效性 ----
        if not p.exists():
            print_err("路径不存在，跳过后继扫描")
            summary["failed"] += 1
            continue

        if not is_git_repo(p):
            print_err("不是Git仓库")
            summary["failed"] += 1
            continue

        # ---- 团队配置 ----
        project_config = load_project_config(p)
        current_branch = get_current_branch(p)

        if current_branch:
            print(f"     {dim('当前分支:')} {cyan(current_branch)}")

        # ---- 分支保护警告 ----
        protected = get_protected_branches(project_config)
        if is_branch_protected(current_branch, protected):
            if args.yes:
                print_warn(f"⚠ 在保护分支 {bold(current_branch)} 上操作（已通过 --yes 跳过确认）")
            else:
                print_warn(f"⚠ 你在 {bold(current_branch)} 分支上直接提交！")
                print(f"     {yellow('建议：')}")
                print(f"       1. git checkout -b feature/你的功能名")
                print(f"       2. 在新分支上开发")
                print(f"       3. 通过 Pull Request 合并到 {current_branch}")
                confirm = input(f"     {yellow('仍要继续？(y/N): ')}")
                if confirm.lower() not in ("y", "yes"):
                    print(yellow("    已取消"))
                    continue

        # ---- 拉取远程 ----
        if has_remote(p):
            pull_ok, pull_msg, has_conflict = fetch_and_pull(p)
            if has_conflict:
                print_err(pull_msg)
                summary["failed"] += 1
                continue
            elif pull_ok and "无远程" not in pull_msg and "已是最新" not in pull_msg:
                print_ok(pull_msg)

        # ---- 检查变更 ----
        try:
            changes = get_uncommitted_changes(p)
        except RuntimeError as e:
            print_err(f"检测变更失败: {e}")
            summary["failed"] += 1
            continue

        if not changes:
            ahead, _ = get_remote_status(p, skip_fetch=True)
            if ahead > 0:
                print_warn(f"本地领先 {ahead} 个提交，正在推送...")
                ok, msg = push_current_branch(p)
                if ok:
                    print_ok("已推送到远程")
                    summary["pushed"] += 1
                else:
                    print_warn(f"推送失败: {msg[:150]}")
                summary["ok"] += 1
            else:
                print_ok("没有变更，一切干净")
                summary["ok"] += 1
            continue

        # ---- 有变更：add + commit + push ----
        print(f"    发现 {len(changes)} 个未提交变更:")
        for status, filepath in changes[:10]:
            icon = green("M") if status == "M" else yellow("?") if status == "?" else status
            print(f"      {icon} {filepath}")
        if len(changes) > 10:
            print(f"      ... 还有 {len(changes) - 10} 个")

        try:
            run_git(p, ["add", "."])

            # 使用团队配置的提交模板
            template, style = get_commit_template(project_config)
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
            if style == "conventional":
                commit_msg = f"🔄 chore: gitsync 自动同步 {timestamp}"
            else:
                commit_msg = f"🔄 gitsync 自动同步 {timestamp}"

            run_git(p, ["commit", "--no-gpg-sign", "-m", commit_msg])
            print_ok(f"已提交: {commit_msg}")

            # 推送
            ok, msg = push_current_branch(p)
            if ok:
                print_ok("已推送到远程")
                summary["pushed"] += 1
            else:
                print_warn(f"推送失败: {msg[:150]}")

            summary["ok"] += 1
            summary["total_changes"] += len(changes)

        except RuntimeError as e:
            print_err(f"自动提交失败: {e}")
            summary["failed"] += 1

    # ---- 汇总 ----
    _print_scan_report(summary)


def _print_scan_report(summary):
    """打印扫描汇总报告"""
    print(f"\n  {dim('─' * 50)}")
    print(f"  {bold('📊 扫描报告')}")
    print(f"  {dim('─' * 50)}")
    if summary["ok"] > 0:
        print(f"  ✅ 成功扫描: {summary['ok']} 个仓库")
    if summary["total_changes"] > 0:
        print(f"  📝 变更提交: {summary['total_changes']} 个文件")
    if summary["pushed"] > 0:
        print(f"  📤 推送成功: {summary['pushed']} 次")
    if summary["failed"] > 0:
        print(f"  ❌ 扫描失败: {summary['failed']} 个仓库")
    print()


# ============================================================
# gitsync sync — 团队完整同步（NEW）
# ============================================================

def cmd_sync(args):
    """
    团队协作核心命令：fetch → pull → add → commit → push。
    完全分支感知，支持 .gitsyncrc 团队配置。
    """
    # 确定目标路径
    if args.path:
        target = str(Path(args.path).resolve())
    else:
        # 默认用当前目录
        target = str(Path.cwd())

    # 如果不在注册列表中，自动检测
    config = load_config()
    if target not in config.get("repos", []):
        if is_git_repo(target):
            print_warn("该仓库未注册，正在自动注册...")
            config.setdefault("repos", []).append(target)
            save_config(config)

    p = Path(target)
    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        print(f"  → 先用 {blue('gitsync init')} 或 {blue('git clone')} 获取仓库")
        sys.exit(1)

    project_config = load_project_config(p)
    timer = Timer()

    print(f"\n  {bold('gitsync sync')} — 团队同步")
    print(f"  {dim('─' * 50)}")
    print(f"  📁 {bold(p.name)}")
    print(f"  📍 {p}")

    # ---- Step 1: 检测当前分支 ----
    print_step("1/6", "检测当前分支...")
    current_branch = get_current_branch(p)
    if not current_branch:
        print_err("无法检测当前分支（可能处于 detached HEAD 状态）")
        print("  → 运行: git checkout -b main")
        sys.exit(1)
    print_ok(f"当前分支: {cyan(current_branch)}")

    # ---- 分支保护警告 ----
    protected = get_protected_branches(project_config)
    if is_branch_protected(current_branch, protected):
        if args.yes:
            print_warn(f"⚠ 在保护分支 {bold(current_branch)} 上操作（已通过 --yes 跳过确认）")
        else:
            print(f"\n  {yellow('⚠')}  {yellow(bold('保护分支警告'))}")
            print(f"  {yellow('─' * 35)}")
            print(f"  你正在 {bold(current_branch)} 分支上直接提交！")
            print(f"  ")
            print(f"  {yellow('推荐做法：')}")
            print(f"    1. git checkout -b feature/你的功能名")
            print(f"    2. 在新分支上开发并 sync")
            print(f"    3. 在GitHub上创建 Pull Request 合并到 {current_branch}")
            print(f"  ")
            confirm = input(f"  {yellow('确定要直接在 ' + current_branch + ' 上提交？(y/N): ')}")
            if confirm.lower() not in ("y", "yes"):
                print(yellow("  已取消"))
                return

    # ---- Step 2: 拉取远程 ----
    print_step("2/6", "同步远程仓库...")
    if has_remote(p):
        remote_url = get_remote_url(p)
        safe_url = remote_url
        if remote_url and "@" in remote_url:
            safe_url = "https://" + remote_url.split("@")[-1] if "@" in remote_url else remote_url
        print(f"    远程: {dim(safe_url)}")

        pull_ok, pull_msg, has_conflict = fetch_and_pull(p)
        if has_conflict:
            print_err(pull_msg)
            print(f"\n  {yellow('💡 需要手动处理冲突：')}")
            print(f"    1. 查看冲突文件: git status")
            print(f"    2. 编辑冲突文件，解决 <<<<<<< ======= >>>>>>> 标记")
            print(f"    3. git add <已解决的文件>")
            print(f"    4. git commit")
            print(f"    5. gitsync sync")
            sys.exit(1)
        elif pull_ok:
            if "无远程" in pull_msg:
                print_ok("无远程仓库（本地仓库模式）")
            elif "已是最新" in pull_msg:
                print_ok("已是最新")
            else:
                print_ok(pull_msg)
    else:
        print_ok("无远程仓库（本地仓库模式）")

    # ---- Step 3: 检查变更 ----
    print_step("3/6", "检查本地变更...")
    try:
        changes = get_uncommitted_changes(p)
    except RuntimeError as e:
        print_err(f"检测变更失败: {e}")
        sys.exit(1)

    if not changes:
        # 检查是否有未推送的提交（前面 fetch_and_pull 已经 fetch 过了）
        ahead, _ = get_remote_status(p, skip_fetch=True)
        if ahead > 0:
            print_ok(f"无未提交变更，但有 {ahead} 个本地提交未推送")

            print_step("4/6", "跳过提交（无变更）")
            print_step("5/6", "跳过提交（无变更）")

            print_step("6/6", "推送本地提交...")
            ok, msg = push_current_branch(p)
            if ok:
                print_ok(f"已推送 {ahead} 个提交到 origin/{current_branch}")
            else:
                print_warn(f"推送失败: {msg[:200]}")
        else:
            print_ok("没有变更，一切干净")
            print(f"\n  {green('✅ 已是最新！')}")
            # 显示最近团队动态
            commits = get_recent_commits(p, 3)
            if commits:
                print_team_header("👥 团队动态（最近提交）")
                for c in commits:
                    print(f"    {dim(c['hash'])} {c['author']:<12} {c['message'][:50]}")
                    print(f"         {dim(c['date'])}")
        timer.step("同步完成")
        return

    # ---- Step 4: 显示变更 ----
    print_step("4/6", "显示变更文件...")
    staged = [c for c in changes if c[0] in ("M", "A", "D", "R")]
    unstaged = [c for c in changes if c[0] in ("?", " ")]

    if staged:
        print(f"    已修改/暂存: {len(staged)} 个文件")
        for status, filepath in staged[:8]:
            icon = {"M": green("M"), "A": green("A"), "D": red("D"), "R": cyan("R")}.get(status, status)
            print(f"      {icon} {filepath}")
        if len(staged) > 8:
            print(f"      ... 还有 {len(staged) - 8} 个")
    if unstaged:
        print(f"    新增/未跟踪: {len(unstaged)} 个文件")
        for status, filepath in unstaged[:8]:
            print(f"      {yellow('?')} {filepath}")
        if len(unstaged) > 8:
            print(f"      ... 还有 {len(unstaged) - 8} 个")

    # ---- Step 5: 提交 ----
    print_step("5/6", "提交变更...")
    run_git(p, ["add", "."])

    # 构建提交信息
    if args.message:
        commit_msg = args.message
    else:
        template, style = get_commit_template(project_config)
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')

        # 尝试从变更中推断类型
        change_files = [fp for _, fp in changes]
        if any(fp.startswith("doc") or fp.endswith(".md") for fp in change_files):
            commit_type = "docs"
        elif any(fp.startswith("test") for fp in change_files):
            commit_type = "test"
        elif any(fp.endswith((".py", ".js", ".ts", ".java", ".c", ".cpp")) for fp in change_files):
            # 检查是否有新增文件 vs 修改文件
            has_new = any(s == "?" for s, _ in changes)
            commit_type = "feat" if has_new else "fix"
        else:
            commit_type = "chore"

        if style == "conventional":
            commit_msg = f"{commit_type}: gitsync 自动同步 {timestamp}"
        else:
            commit_msg = f"🔄 gitsync 自动同步 {timestamp}"

    run_git(p, ["commit", "--no-gpg-sign", "-m", commit_msg])
    print_ok(f"已提交: {dim(commit_msg)}")

    # ---- Step 6: 推送 ----
    print_step("6/6", "推送到远程...")
    if has_remote(p):
        ok, msg = push_current_branch(p)
        if ok:
            print_ok(f"已推送到 origin/{current_branch}")
        else:
            print_err(f"推送失败: {msg[:200]}")
            if "non-fast-forward" in msg.lower():
                print(f"\n  {yellow('💡 可能是队友在你之前推送了代码。')}")
                print(f"  {yellow('    请重新运行')} {blue('gitsync sync')}")
            sys.exit(1)
    else:
        print_warn("无远程仓库，提交仅保存在本地")

    total_time = timer.total()
    print(f"\n  {green('✅ 同步完成！')}  {dim(f'耗时: {total_time:.1f}s')}")
    print(f"  {green('─' * 45)}")
    print(f"  分支: {cyan(current_branch)}")
    print(f"  提交: {len(changes)} 个文件")
    if has_remote(p):
        print(f"  远程: {green('已推送')}")
    print()


# ============================================================
# gitsync clone — 新人一键上手（NEW）
# ============================================================

def cmd_clone(args):
    """
    克隆仓库并自动注册，读取 .gitsyncrc 完成新人配置。
    """
    url = args.url
    target_dir = args.dir if args.dir else None

    print(f"\n  {bold('gitsync clone')} — 加入团队项目")
    print(f"  {dim('─' * 50)}")
    print(f"  仓库: {cyan(url)}")

    # 推断目录名
    if not target_dir:
        # 从URL提取: https://github.com/user/repo.git → repo
        url_part = url.rstrip("/").rstrip(".git")
        target_dir = url_part.split("/")[-1]
        print(f"  目录: {target_dir}")

    target_path = Path(target_dir).resolve()

    if target_path.exists():
        print_err(f"目录已存在: {target_path}")
        print(f"  → 如果已经是git仓库，直接运行 {blue('gitsync register ' + str(target_path))}")
        sys.exit(1)

    # 检查环境
    print_step("1/3", "检查环境...")
    if not check_git():
        print_err("未检测到Git，请先安装: https://git-scm.com/downloads")
        sys.exit(1)
    print_ok("Git 已就绪")

    # Step 1: git clone
    print_step("2/3", f"克隆仓库（约5-30秒）...")
    print_wait("正在克隆")
    result = subprocess.run(
        ["git", "clone", url, str(target_path)],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300
    )
    if result.returncode != 0:
        print_fail()
        err = result.stderr.strip()
        if "Permission denied" in err or "could not read" in err:
            print_err("无法访问仓库（可能是私有仓库或URL错误）")
            print("  → 确认你有仓库的访问权限")
            print("  → 使用 SSH URL 或包含 Token 的 HTTPS URL")
        else:
            print_err(f"克隆失败: {err[:200]}")
        sys.exit(1)
    print_done()

    # Step 2: 注册
    print_step("3/3", "注册并配置...")

    # 自动注册
    config = load_config()
    if str(target_path) not in config.get("repos", []):
        config.setdefault("repos", []).append(str(target_path))
        save_config(config)
        print_ok("已自动注册到监护列表")

    # 读取 .gitsyncrc
    project_config = load_project_config(target_path)
    if project_config:
        project_name = project_config.get("project", target_path.name)
        print_ok(f"发现团队配置: {bold(project_name)}")

        # 显示团队信息
        team = project_config.get("team", [])
        if team:
            print(f"\n  👥 {bold('团队成员:')}")
            for member in team:
                role_icon = {"maintainer": "👑", "developer": "💻", "reviewer": "👀"}.get(
                    member.get("role", ""), "👤")
                print(f"    {role_icon} {member['name']} ({member.get('role', 'member')})")

        # 显示规范
        rules = project_config.get("rules", {})
        if rules:
            print(f"\n  📏 {bold('团队规范:')}")
            style = rules.get("commit_style", "conventional")
            print(f"    提交风格: {cyan(style)}")
            protected = rules.get("protect_branches", [])
            if protected:
                print(f"    保护分支: {yellow(', '.join(protected))}")

        # 若仓库缺少 .gitignore，按团队模板补齐
        _tpl = project_config.get("templates", {}).get("gitignore")
        if _tpl and not (target_path / ".gitignore").exists():
            _c, _a, _ = write_gitignore(target_path, _tpl)
            if _c or _a:
                print_ok(f"已按团队模板生成 .gitignore（{_tpl}）")

        # 运行 setup_commands
        setup_cmds = project_config.get("onboarding", {}).get("setup_commands", [])
        if setup_cmds:
            print(f"\n  🔧 {bold('运行初始化命令:')}")
            for cmd in setup_cmds:
                print(f"    → {cmd}")
                result = subprocess.run(
                    cmd, shell=True, cwd=str(target_path),
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120
                )
                if result.returncode == 0:
                    print_ok(f"{cmd}")
                else:
                    print_warn(f"{cmd} 可能失败: {result.stderr.strip()[:100]}")

        # 显示快速上手
        getting_started = project_config.get("onboarding", {}).get("getting_started", "")
    else:
        getting_started = "运行 gitsync sync 开始同步"

    print(f"\n  {green('✅ 团队项目已就绪！')}")
    print(f"  {green('─' * 45)}")
    print(f"  本地路径: {target_path}")
    current_branch = get_current_branch(target_path)
    if current_branch:
        print(f"  当前分支: {cyan(current_branch)}")
    print(f"  ")
    print(f"  {bold('开始工作:')}")
    print(f"    cd {target_path}")
    print(f"    gitsync sync         # 拉取最新 + 提交 + 推送")
    print(f"    gitsync status       # 查看团队状态")
    print(f"    gitsync team info    # 团队信息")
    print()


# ============================================================
# gitsync status — 团队状态面板（NEW）
# ============================================================

def cmd_status(args):
    """显示团队视角的仓库状态"""
    if args.path:
        target = str(Path(args.path).resolve())
    else:
        target = str(Path.cwd())

    p = Path(target)
    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        print(f"  → 使用 {blue('gitsync clone')} 或 {blue('gitsync init')} 创建仓库")
        sys.exit(1)

    project_config = load_project_config(p)
    current_branch = get_current_branch(p)
    remote_url = get_remote_url(p)

    print_team_header(f"📊 gitsync status — {bold(p.name)}")

    # 基本信息
    print(f"  项目: {bold(p.name)}")
    print(f"  路径: {p}")
    print(f"  分支: {cyan(current_branch) if current_branch else red('(detached HEAD)')}")

    if project_config:
        print(f"  团队: {green('已配置')} ({project_config.get('project', '')})")
        rules = project_config.get("rules", {})
        protected = rules.get("protect_branches", [])
        if is_branch_protected(current_branch, protected):
            print(f"        {yellow('🛡 当前在保护分支上')}")
    else:
        print(f"  团队: {dim('未配置')} → {blue('gitsync team init')}")

    # 远程信息
    print(f"\n  {bold('🌐 远程仓库')}")
    print(f"  {dim('─' * 35)}")
    ahead, behind = 0, 0
    if remote_url:
        safe_url = remote_url
        if "@" in safe_url:
            parts = safe_url.split("@")
            safe_url = "https://" + parts[-1] if len(parts) > 1 else safe_url
        print(f"  origin → {dim(safe_url)}")

        ahead, behind = get_remote_status(p)
        if ahead == 0 and behind == 0:
            print(f"  状态: {green('✅ 与远程同步')}")
        elif ahead > 0 and behind == 0:
            print(f"  状态: {yellow(f'📤 领先 {ahead} 个提交（待推送）')}")
        elif ahead == 0 and behind > 0:
            print(f"  状态: {yellow(f'📥 落后 {behind} 个提交（需拉取）')}")
        else:
            print(f"  状态: {red(f'⚠ 分叉！领先 {ahead} / 落后 {behind}')}")
    else:
        print(f"  {dim('无远程仓库（本地模式）')}")

    # 本地变更
    print(f"\n  {bold('📝 本地状态')}")
    print(f"  {dim('─' * 35)}")
    try:
        changes = get_uncommitted_changes(p)
        if changes:
            print(f"  未提交变更: {yellow(str(len(changes)) + ' 个文件')}")
            for status, filepath in changes:
                icon_map = {"M": green("M"), "A": green("A"), "D": red("D"), "R": cyan("R"), "?": yellow("?")}
                icon = icon_map.get(status, status)
                print(f"    {icon} {filepath}")
        else:
            print(f"  工作区: {green('干净')}")
    except RuntimeError:
        print(f"  {red('无法检测变更')}")

    # 团队动态
    print(f"\n  {bold('👥 团队动态')}（最近5次提交）")
    print(f"  {dim('─' * 35)}")
    commits = get_recent_commits(p, 5)
    if commits:
        for c in commits:
            # 截断消息
            msg = c["message"][:55] + ("..." if len(c["message"]) > 55 else "")
            print(f"  {dim(c['hash'])}  {cyan(c['author']):<14} {msg}")
            print(f"  {dim(' ' * 8 + c['date'])}")
    else:
        print(f"  {dim('尚无提交')}")

    # 提示下一步
    print(f"\n  {dim('─' * 50)}")
    if changes:
        print(f"  → {blue('gitsync sync')} 同步变更到远程")
    elif ahead > 0:
        print(f"  → {blue('gitsync sync')} 推送本地提交")
    elif behind > 0:
        print(f"  → {blue('gitsync sync')} 拉取远程更新")
    else:
        print(f"  {green('✅ 一切就绪！')}")
    print()


# ============================================================
# gitsync share — 分享给队友（v2.1 增强：支持协作者邀请和部署密钥）
# ============================================================

def cmd_share(args):
    """生成分享指引 + 帮队友获得仓库访问权限"""
    if args.path:
        target = str(Path(args.path).resolve())
    else:
        target = str(Path.cwd())

    p = Path(target)
    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        sys.exit(1)

    remote_url = get_remote_url(p)
    project_config = load_project_config(p)
    project_name = project_config.get("project", p.name) if project_config else p.name

    # 生成干净的 URL（去掉 Token）
    share_url = remote_url
    if share_url and "@" in share_url:
        share_url = "https://" + share_url.split("@")[-1] if "@" in share_url else share_url
    if not share_url:
        share_url = f"<请先将仓库推送到GitHub: gitsync init {target}>"

    # 提取 owner/repo 用于 API 操作
    owner, repo = parse_github_url(remote_url) if remote_url else (None, None)
    token = resolve_token(args) if owner and repo else None

    print(f"\n  {bold('📋 gitsync share')} — 分享给队友")
    print(f"  {dim('═' * 55)}")
    print(f"  ")
    print(f"  {bold('项目:')} {project_name}")
    print(f"  {bold('仓库:')} {dim(share_url)}")
    print(f"  ")

    # ---- 权限管理区 ----
    if owner and repo and token:
        print(f"  {bold('🔑 授予访问权限')}  {dim('（解决私有仓库队友无法 clone 的问题）')}")
        print(f"  {dim('─' * 50)}")
        print(f"  ")
        print(f"  {green('A')}) {bold('邀请协作者')} — 最佳方式，队友用自己的 GitHub 账号")
        print(f"     {dim('gitsync team add-member <GitHub用户名>')}")
        print(f"  ")
        print(f"  {yellow('B')}) {bold('生成只读部署密钥')} — 快速只读分享（SSH 密钥）")
        print(f"     {dim('gitsync share --deploy-key')}")
        print(f"  ")

        # 如果指定了 --grant，立即添加协作者
        if args.grant:
            print(f"  {bold('邀请协作者...')}")
            print_wait(f"正在邀请 {args.grant}")
            ok, msg = add_collaborator(token, owner, repo, args.grant, args.permission or "push")
            if ok:
                print_done()
                print_ok(msg)
                # 更新 .gitsyncrc 中的团队列表
                if project_config:
                    team = project_config.get("team", [])
                    if not any(m["name"] == args.grant for m in team):
                        team.append({"name": args.grant, "role": args.permission or "developer"})
                        project_config["team"] = team
                        save_project_config(p, project_config)
                        print_ok(f"已将 {args.grant} 加入 .gitsyncrc 团队列表")
            else:
                print_fail()
                print_err(msg)
            print(f"  ")

        # 如果指定了 --deploy-key，生成部署密钥
        if args.deploy_key:
            print(f"  {bold('生成部署密钥...')}")
            print_wait("正在生成 SSH 密钥对")
            ok, pub_key, priv_key, msg = create_deploy_key(
                token, owner, repo, f"gitsync-{repo}", read_only=True
            )
            if ok:
                print_done()
                print_ok(msg)
                print(f"\n  {yellow('⚠')} {bold('私钥仅显示一次，请妥善保存！')}")
                print(f"  {dim('─' * 50)}")
                print(f"  {bold('队友使用方法：')}")
                print(f"  ")
                print(f"  1. 将以下私钥保存到文件（如 deploy_key）：")
                print(f"  {dim('─' * 45)}")
                print(priv_key)
                print(f"  {dim('─' * 45)}")
                print(f"  ")
                print(f"  2. 设置权限: {dim('chmod 600 deploy_key')}  (Linux/Mac)")
                print(f"  3. 克隆仓库:")
                ssh_url = f"git@github.com:{owner}/{repo}.git"
                clone_cmd = cyan('GIT_SSH_COMMAND="ssh -i ./deploy_key" git clone ' + ssh_url)
                print(f"     {clone_cmd}")
                print(f"  ")
                print(f"  {yellow('💡 提示：')} 部署密钥是 {bold('只读')} 的，队友只能拉取不能推送。")
                print(f"      如需读写权限，请用 {blue('gitsync team add-member <用户名>')}")
            else:
                print_fail()
                print_err(msg)

        print(f"  {dim('─' * 50)}")
        print(f"  ")

    elif not token and owner and repo:
        print(f"  {bold('🔑 授予访问权限')}")
        print(f"  {dim('─' * 50)}")
        print(f"  {yellow('⚠')} 未检测到 GitHub Token，无法自动管理权限。")
        print(f"  ")
        print(f"  设置 Token 后即可使用：")
        print(f"    $env:GITHUB_TOKEN='ghp_xxx'     # PowerShell")
        print(f"    export GITHUB_TOKEN='ghp_xxx'   # Bash")
        print(f"    然后重新运行: {blue('gitsync share --grant <队友GitHub用户名>')}")
        print(f"  {dim('─' * 50)}")
        print(f"  ")

    # ---- 克隆方式 ----
    print(f"  {bold('📥 队友克隆方式')}")
    print(f"  {dim('─' * 50)}")
    print(f"  ")
    print(f"  {green('方式一')} {bold('（推荐）')} — 队友也装了 gitsync：")
    print(f"  {cyan('gitsync clone')} {share_url}")
    print(f"  ")
    print(f"  {yellow('方式二')} — 纯 git：")
    print(f"  git clone {share_url}")
    print(f"  cd {p.name}")
    print(f"  gitsync register .")
    print(f"  ")
    print(f"  {dim('方式三')} — 队友还没有 gitsync：")
    print(f"  分享 gitsync 文件夹 → 运行 setup.bat → 然后方式一")
    print(f"  ")

    # 团队规范提醒
    if project_config:
        rules = project_config.get("rules", {})
        print(f"  {bold('📏 团队规范提醒')}")
        print(f"  {dim('─' * 50)}")
        style = rules.get("commit_style", "conventional")
        print(f"  提交风格: {cyan(style)}")
        protected = rules.get("protect_branches", [])
        if protected:
            print(f"  保护分支: {yellow(', '.join(protected))}")
            print(f"  {dim('  （不能直接在保护分支上推送，需通过 Pull Request）')}")
        print()

    print(f"  {dim('═' * 55)}")
    print(f"  {green('✅')} 把上面任何一段发给队友即可！\n")


# ============================================================
# gitsync team — 团队配置管理（NEW）
# ============================================================

def cmd_team(args):
    """团队配置管理：init / info / add-member / remove-member / onboard"""
    subcmd = args.team_command

    if subcmd == "init":
        _team_init(args)
    elif subcmd == "info":
        _team_info(args)
    elif subcmd == "add-member":
        _team_add_member(args)
    elif subcmd == "remove-member":
        _team_remove_member(args)
    elif subcmd == "onboard":
        _team_onboard(args)
    else:
        print_err(f"未知的 team 子命令: {subcmd}")
        print(f"  可用: {blue('init')}, {blue('info')}, {blue('add-member')}, {blue('remove-member')}, {blue('onboard')}")


def _resolve_team_target(args):
    """解析 team 命令的目标路径"""
    if hasattr(args, 'path') and args.path:
        return str(Path(args.path).resolve())
    else:
        return str(Path.cwd())


def _team_init(args):
    """初始化团队配置：创建 .gitsyncrc"""
    target = _resolve_team_target(args)
    p = Path(target)

    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        print(f"  → 先用 {blue('gitsync init --team')} 创建团队仓库")
        sys.exit(1)

    if load_project_config(p):
        overwrite = input(f"  .gitsyncrc 已存在，覆盖？(y/N): ")
        if overwrite.lower() not in ("y", "yes"):
            print(yellow("  已取消"))
            return

    print_team_header("🧑‍🤝‍🧑 gitsync team init")
    print(f"  项目: {bold(p.name)}")
    print(f"  路径: {p}")
    print()

    # 收集信息
    project_name = input(f"  项目名 ({p.name}): ").strip() or p.name
    description = input(f"  项目描述: ").strip()
    maintainer = input(f"  你的名字: ").strip()

    if not maintainer:
        # 尝试从 git config 获取
        try:
            result = subprocess.run(
                ["git", "config", "user.name"],
                capture_output=True, text=True, encoding="utf-8", timeout=5, cwd=str(p)
            )
            maintainer = result.stdout.strip()
        except Exception:
            pass
        if not maintainer:
            maintainer = "unknown"

    commit_style = input(f"  提交风格 [conventional/simple] (conventional): ").strip() or "conventional"
    protect_main = input(f"  保护 main/master 分支？(Y/n): ").strip().lower() in ("", "y", "yes")

    # 生成配置
    config = {
        "version": "2.0",
        "project": project_name,
        "description": description or f"{project_name} 项目",
        "team": [
            {"name": maintainer, "role": "maintainer"}
        ],
        "rules": {
            "protect_branches": ["main", "master", "release/*"] if protect_main else [],
            "commit_style": commit_style,
            "commit_template": "{type}: {message}" if commit_style == "conventional" else "{message}",
            "pull_before_push": True,
            "require_gpg_sign": False
        },
        "templates": {
            "gitignore": _detect_project_type(p)
        },
        "onboarding": {
            "setup_commands": [],
            "getting_started": "运行 gitsync sync 开始同步"
        }
    }

    # 自动检测依赖与 FPGA 上手提示
    config["onboarding"]["setup_commands"] = _detect_setup_commands(p)
    _fpga_hint = _fpga_getting_started_hint(p)
    if _fpga_hint:
        config["onboarding"]["getting_started"] = (
            _fpga_hint + "\n" + config["onboarding"]["getting_started"]
        )

    save_project_config(p, config)

    # 自动提交 .gitsyncrc
    run_git(p, ["add", PROJECT_CONFIG_FILE])
    has_changes = get_uncommitted_changes(p)
    if any(fp == PROJECT_CONFIG_FILE for _, fp in has_changes):
        run_git(p, ["commit", "--no-gpg-sign", "-m", "🔧 chore: 添加 gitsync 团队配置"])
        print_ok(".gitsyncrc 已提交到本地仓库")

    print(f"\n  {green('✅ 团队配置初始化完成！')}")
    print()
    print(f"  {bold('下一步:')}")
    print(f"    1. {blue('gitsync gitignore')}   生成 .gitignore（按项目类型）")
    print(f"    2. {blue('gitsync sync')}        推送到远程（包括 .gitsyncrc）")
    print(f"    3. {blue('gitsync share')}       生成分享指引发给队友")
    print(f"    4. 队友运行 {cyan('gitsync clone <url>')}  加入团队")
    print()


def _team_info(args):
    """显示团队配置信息"""
    target = _resolve_team_target(args)
    p = Path(target)

    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        sys.exit(1)

    project_config = load_project_config(p)
    if not project_config:
        print_warn("未找到团队配置 (.gitsyncrc)")
        print(f"  → 运行 {blue('gitsync team init')} 初始化")
        return

    print_team_header(f"🧑‍🤝‍🧑 团队信息 — {project_config.get('project', p.name)}")
    print(f"  版本: {project_config.get('version', '?')}")
    print(f"  描述: {project_config.get('description', '')}")

    # 团队成员
    team = project_config.get("team", [])
    print(f"\n  {bold('👥 团队成员:')}")
    for member in team:
        role = member.get("role", "member")
        role_icon = {"maintainer": "👑", "developer": "💻", "reviewer": "👀"}.get(role, "👤")
        print(f"    {role_icon} {member['name']} — {role}")

    if len(team) <= 1:
        print(f"    {dim('（只有你一个人，用 gitsync share 邀请队友吧）')}")

    # 规范
    rules = project_config.get("rules", {})
    print(f"\n  {bold('📏 团队规范:')}")
    print(f"    提交风格: {cyan(rules.get('commit_style', '?'))}")
    print(f"    提交模板: {dim(rules.get('commit_template', '?'))}")
    protected = rules.get("protect_branches", [])
    print(f"    保护分支: {yellow(', '.join(protected)) if protected else dim('无')}")
    print(f"    推送前拉取: {green('✓') if rules.get('pull_before_push') else red('✗')}")

    # 模板
    templates = project_config.get("templates", {})
    print(f"\n  {bold('📐 模板:')}")
    for key, value in templates.items():
        label = TEMPLATE_LABELS.get(value, value)
        print(f"    {key}: {cyan(value)}（{label}）")

    # 上手
    onboarding = project_config.get("onboarding", {})
    setup_cmds = onboarding.get("setup_commands", [])
    if setup_cmds:
        print(f"\n  {bold('🔧 初始化命令:')}")
        for cmd in setup_cmds:
            print(f"    → {cmd}")
    print(f"  上手提示: {dim(onboarding.get('getting_started', ''))}")

    print()


def _team_add_member(args):
    """通过 GitHub API 邀请协作者加入仓库"""
    target = _resolve_team_target(args)
    p = Path(target)

    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        sys.exit(1)

    username = args.username
    if not username:
        print_err("请指定队友的 GitHub 用户名")
        print(f"  用法: {blue('gitsync team add-member <GitHub用户名>')}")
        sys.exit(1)

    remote_url = get_remote_url(p)
    owner, repo = parse_github_url(remote_url)
    if not owner or not repo:
        print_err("无法解析远程仓库地址，请确认已关联 GitHub 仓库")
        print(f"  当前 remote: {remote_url or '无'}")
        sys.exit(1)

    token = resolve_token(args)
    if not token:
        print_err("未找到 GitHub Token，无法管理协作者")
        print(f"  → 设置环境变量: $env:GITHUB_TOKEN='ghp_xxx'")
        sys.exit(1)

    permission = args.permission or "push"

    print_team_header("👤 gitsync team add-member")
    print(f"  仓库: {cyan(f'{owner}/{repo}')}")
    print(f"  用户: {bold(username)}")
    print(f"  权限: {yellow(permission)}")
    print()

    print_wait("正在发送邀请")
    ok, msg = add_collaborator(token, owner, repo, username, permission)
    if ok:
        print_done()
        print_ok(msg)
        print(f"\n  {green('📨 邀请链接:')}")
        print(f"  {dim('https://github.com/' + owner + '/' + repo + '/invitations')}")
        # 更新 .gitsyncrc
        project_config = load_project_config(p)
        if project_config:
            team = project_config.get("team", [])
            if not any(m["name"] == username for m in team):
                team.append({"name": username, "role": permission})
                project_config["team"] = team
                save_project_config(p, project_config)
                print_ok(f"已将 {username} 加入 .gitsyncrc 团队列表")
        print(f"\n  {yellow('💡')} 队友接受邀请后，就可以用 {blue('gitsync clone')} 克隆仓库了。")
    else:
        print_fail()
        print_err(msg)
        sys.exit(1)


def _team_remove_member(args):
    """从 GitHub 仓库中移除协作者"""
    target = _resolve_team_target(args)
    p = Path(target)

    if not is_git_repo(p):
        print_err(f"不是Git仓库: {p}")
        sys.exit(1)

    username = args.username
    remote_url = get_remote_url(p)
    owner, repo = parse_github_url(remote_url)
    if not owner or not repo:
        print_err("无法解析远程仓库地址")
        sys.exit(1)

    token = resolve_token(args)
    if not token:
        print_err("未找到 GitHub Token")
        sys.exit(1)

    confirm = input(f"  确认从 {owner}/{repo} 移除协作者 {bold(username)}？(y/N): ")
    if confirm.lower() not in ("y", "yes"):
        print(yellow("  已取消"))
        return

    endpoint = f"/repos/{owner}/{repo}/collaborators/{username}"
    try:
        github_api_delete(token, endpoint)
        print_ok(f"已从仓库移除 {username}")
        # 更新 .gitsyncrc
        project_config = load_project_config(p)
        if project_config:
            project_config["team"] = [m for m in project_config.get("team", [])
                                       if m["name"] != username]
            save_project_config(p, project_config)
    except RuntimeError as e:
        print_err(f"移除失败: {e}")


def _team_onboard(args):
    """新人上手：从URL克隆并完成所有配置"""
    url = args.url
    print_team_header("🧑‍🤝‍🧑 gitsync team onboard")
    print(f"  从 {cyan(url)} 加入团队")
    print()

    # 直接复用 clone 命令的逻辑
    class CloneArgs:
        pass
    clone_args = CloneArgs()
    clone_args.url = url
    clone_args.dir = None
    cmd_clone(clone_args)


# ============================================================
# 主入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        prog="gitsync",
        description="Git小白也能用的团队协作助手 — 自动扫描、提交、推送",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
{blue('基础命令（单人）:')}

  gitsync init <路径>                  把文件夹变成GitHub仓库（支持 --team）
  gitsync register <路径>              注册仓库到监护列表
  gitsync unregister <路径>            从监护列表移除
  gitsync list                         查看所有已注册仓库
  gitsync watch [路径]                 自动扫描变更并推送

{blue('团队命令（NEW）:')}

  gitsync sync [路径]                  完整团队同步：拉取→提交→推送
  gitsync clone <url> [目录]           加入团队项目（一键克隆+配置）
  gitsync status [路径]                查看团队状态面板
  gitsync share [路径]                 生成分享指引 + 授予队友权限
  gitsync share --grant <GitHub用户名>  邀请队友为仓库协作者
  gitsync share --deploy-key            生成只读 SSH 部署密钥
  gitsync gitignore [路径]             按项目类型生成 .gitignore（支持 FPGA/Vivado）

{blue('配置命令:')}

  gitsync team init [路径]             初始化团队配置（创建 .gitsyncrc）
  gitsync team info [路径]             查看团队配置
  gitsync team add-member <用户名>      邀请队友加入 GitHub 仓库
  gitsync team remove-member <用户名>   从仓库移除协作者
  gitsync team onboard <url>           新人一站式加入团队

{blue('快速上手团队协作:')}

  # 创建者（你）
  gitsync init ./myproject --team      创建团队仓库
  gitsync share                        生成分享链接发给队友

  # 队友
  gitsync clone <上面生成的链接>        一键加入项目

  # 日常开发
  git checkout -b feature/xxx           创建功能分支
  ... 写代码 ...
  gitsync sync                          拉取+提交+推送一气呵成
        """
    )

    subparsers = parser.add_subparsers(
        dest="command",
        title="可用命令",
        metavar=""
    )

    # ---- init ----
    p_init = subparsers.add_parser(
        "init",
        help="把文件夹变成GitHub仓库并推送",
        description="初始化git → 创建GitHub仓库 → 首次推送"
    )
    p_init.add_argument("path", help="要上传的文件夹路径")
    p_init.add_argument("--public", action="store_true", help="创建公开仓库（默认私有）")
    p_init.add_argument("--name", help="GitHub仓库名（默认使用文件夹名）")
    p_init.add_argument("--token", help="GitHub Personal Access Token", metavar="TOKEN")
    p_init.add_argument("--team", action="store_true", help="同时初始化团队配置（创建 .gitsyncrc）")
    p_init.add_argument("--team-desc", help="团队项目描述（配合 --team 使用）")

    # ---- register ----
    p_reg = subparsers.add_parser(
        "register",
        help="注册已有仓库到监护列表"
    )
    p_reg.add_argument("path", help="要注册的仓库路径")

    # ---- unregister ----
    p_unreg = subparsers.add_parser(
        "unregister",
        help="从监护列表移除仓库"
    )
    p_unreg.add_argument("path", help="要移除的仓库路径")

    # ---- list ----
    subparsers.add_parser(
        "list",
        help="查看所有已注册仓库（含团队信息）"
    )

    # ---- watch ----
    p_watch = subparsers.add_parser(
        "watch",
        help="自动监护：扫描变更→提交→推送（分支感知）"
    )
    p_watch.add_argument("path", nargs="?", default=None, help="指定仓库路径（可选）")
    p_watch.add_argument("-y", "--yes", action="store_true", help="跳过保护分支确认")

    # ---- sync (NEW) ----
    p_sync = subparsers.add_parser(
        "sync",
        help="团队同步：拉取→提交→推送（完整工作流）"
    )
    p_sync.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")
    p_sync.add_argument("-m", "--message", help="自定义提交信息", metavar="MSG")
    p_sync.add_argument("-y", "--yes", action="store_true", help="跳过保护分支确认")

    # ---- clone (NEW) ----
    p_clone = subparsers.add_parser(
        "clone",
        help="加入团队项目：克隆仓库+自动配置"
    )
    p_clone.add_argument("url", help="Git仓库URL")
    p_clone.add_argument("dir", nargs="?", default=None, help="目标目录（默认从URL推断）")

    # ---- status (NEW) ----
    p_status = subparsers.add_parser(
        "status",
        help="查看团队状态面板"
    )
    p_status.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")

    # ---- share (NEW) ----
    p_share = subparsers.add_parser(
        "share",
        help="生成分享指引 + 授予仓库访问权限"
    )
    p_share.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")
    p_share.add_argument("--grant", metavar="GITHUB_USERNAME",
                         help="邀请 GitHub 用户为仓库协作者")
    p_share.add_argument("--permission", choices=["pull", "push", "admin"],
                         default="push", help="协作者权限（默认 push）")
    p_share.add_argument("--deploy-key", action="store_true",
                         help="生成只读 SSH 部署密钥供队友下载")
    p_share.add_argument("--token", help="GitHub Personal Access Token", metavar="TOKEN")

    # ---- gitignore (NEW) ----
    p_gitignore = subparsers.add_parser(
        "gitignore",
        help="按项目类型生成/更新 .gitignore（支持 FPGA/Vivado）"
    )
    p_gitignore.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")
    p_gitignore.add_argument("--template", help="指定模板名（如 fpga-vivado）", metavar="NAME")
    p_gitignore.add_argument("--list", action="store_true", help="列出所有可用模板")

    # ---- team (NEW) ----
    p_team = subparsers.add_parser(
        "team",
        help="团队配置管理"
    )
    p_team_sub = p_team.add_subparsers(dest="team_command", metavar="")

    p_team_init = p_team_sub.add_parser("init", help="初始化团队配置（创建 .gitsyncrc）")
    p_team_init.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")

    p_team_info = p_team_sub.add_parser("info", help="查看团队配置")
    p_team_info.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")

    p_team_add = p_team_sub.add_parser("add-member", help="邀请队友加入 GitHub 仓库")
    p_team_add.add_argument("username", help="队友的 GitHub 用户名")
    p_team_add.add_argument("--permission", choices=["pull", "push", "admin"],
                            default="push", help="协作者权限（默认 push）")
    p_team_add.add_argument("--token", help="GitHub Personal Access Token", metavar="TOKEN")
    p_team_add.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")

    p_team_remove = p_team_sub.add_parser("remove-member", help="从仓库移除协作者")
    p_team_remove.add_argument("username", help="要移除的 GitHub 用户名")
    p_team_remove.add_argument("--token", help="GitHub Personal Access Token", metavar="TOKEN")
    p_team_remove.add_argument("path", nargs="?", default=None, help="仓库路径（默认当前目录）")

    p_team_onboard = p_team_sub.add_parser("onboard", help="新人加入团队")
    p_team_onboard.add_argument("url", help="Git仓库URL")

    # ---- 解析 ----
    args = parser.parse_args()

    # ---- 无命令：显示帮助 ----
    if not args.command:
        parser.print_help()
        print(f"\n  {bold('🐣 欢迎使用 gitsync v2.0!')}")
        print(f"  试试团队版新命令：{blue('gitsync sync')} {blue('gitsync clone')} {blue('gitsync status')}\n")
        return

    # ---- 路由 ----
    command_map = {
        "init": cmd_init,
        "register": cmd_register,
        "unregister": cmd_unregister,
        "list": cmd_list,
        "watch": cmd_watch,
        "sync": cmd_sync,
        "clone": cmd_clone,
        "status": cmd_status,
        "share": cmd_share,
        "gitignore": cmd_gitignore,
        "team": cmd_team,
    }

    try:
        command_map[args.command](args)
    except KeyboardInterrupt:
        print(f"\n  {yellow('已取消')}")
        sys.exit(0)
    except RuntimeError as e:
        print_err(f"运行时错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
