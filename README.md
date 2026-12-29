# Task Handoff

换个对话窗口，继续上次的开发。这个 Skill 从当前项目的本地会话里找出相关的用户原话，帮助编程助手核对哪些要求改过、哪些约定仍然有效，再结合代码和测试确认进度。

例如，[示例对话](examples/transcript.json)里先说「原文保留 21 天，从导入日算」，后来问「如果改成 7 天，有哪些影响？」，最后确认「期限改为 9 天，起算点照旧」。接手时应执行的是 **从导入日算起保留 9 天**。中间的 7 天只是讨论过的方案。

## 快速试用

需要 Python 3.9 或更高版本。检索脚本只用标准库，可离线运行，无需 API Key。

```sh
git clone https://github.com/huhao6020-rgb/task-handoff.git
cd task-handoff
python -B scripts/recall.py examples/transcript.json --task examples/task.txt --revisions
```

这条命令只读取仓库自带的示例，会按顺序列出上面三轮用户原话。Windows 可将 `python` 换成 `py -3`，macOS 和 Linux 可用 `python3`。

## 在项目里使用

把整个 `task-handoff` 目录放进编程助手的 Skills 目录，保留 [SKILL.md](SKILL.md) 和脚本的相对位置。加载后，在目标项目中试试这些说法：

- 「继续上次的发票导出，先核对最后定的是 CSV 还是 XLSX。」
- 「我之前在 ZCode 里做了一半，帮我找出还没完成的部分。」
- 「准备换会话，把已确认的决定、当前进度和验收方法保存成交接单。」

也可以在**目标项目根目录**运行下面的命令，把路径替换为实际安装位置：

```sh
python -B "/path/to/task-handoff/scripts/session_recall.py" --cwd . --list
python -B "/path/to/task-handoff/scripts/session_recall.py" --cwd . --task-text "发票导出"
```

支持读取 ZCode、Codex、Claude Code 和 Cline 的本地记录，也可以指定 JSON 或 JSONL 文件。日志格式因版本而异，详见[来源与选择](references/sources.md)。

## 隐私与限制

检索结果会进入当前助手的上下文。只读取有权访问的记录，分享前检查敏感信息。检索可能遗漏变更，遇到冲突时请回看原话并核对实际文件。

主动保存交接单会覆盖目标项目的 `.handoff/latest.md`。如需保持私密，请在该项目中忽略 `.handoff/`。

## 来源

这份 Skill 来自 ZCode 推荐，仓库保留了随附的脚本、示例和参考文档。原始资料未附许可证。
