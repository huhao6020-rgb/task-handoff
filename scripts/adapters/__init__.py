"""Local, read-only history adapters. Only human turns leave an adapter."""
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

MAX_DOCUMENT = 32 * 1024 * 1024
MAX_LINE = 8 * 1024 * 1024
ERRORS = (OSError, ValueError, TypeError, KeyError, sqlite3.Error, RecursionError, OverflowError)


def instant(value, fallback=0):
    try:
        if isinstance(value, str) and not value.replace('.', '', 1).isdigit():
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.timestamp() if dt.tzinfo else dt.replace(tzinfo=timezone.utc).timestamp()
        t = float(value)
        if t > 1e11:
            t /= 1000
        if 0 < t < 253402300799:
            return t
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return fallback


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if t else '?'


def project(cwd):
    p = Path(cwd).expanduser().resolve(strict=True)
    if not p.is_dir():
        raise ValueError('工作目录无效')
    for root in (p, *p.parents):
        if (root / '.git').exists():
            return root
    return p


def inside(p, base):
    try:
        return Path(p).resolve().is_relative_to(Path(base).resolve())
    except (OSError, ValueError, RuntimeError):
        return False


def belongs(directory, root):
    if not isinstance(directory, str) or not directory or not Path(directory).is_absolute():
        return False
    try:
        p = Path(directory).resolve()
        if p == root:
            return True
        if not (root / '.git').exists() or not p.is_relative_to(root):
            return False
        while p != root:
            if (p / '.git').exists():
                return False
            p = p.parent
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def local(path, base):
    return path.is_file() and not path.is_symlink() and inside(path, base)


def machine(obj):
    return any(obj.get(k) for k in ('isMeta', 'isSidechain', 'isCompactSummary',
               'isSynthetic', 'synthetic', 'isApiErrorMessage', 'toolUseResult', 'isToolResult',
               'is_tool_result', 'is_meta', 'is_subagent', 'ignored'))


_TAGS = ('system-reminder|system_reminder|environment_context|environment_details|'
         'turn_aborted|permissions instructions|local-command-stdout|local-command-stderr|'
         'local-command-caveat|ide_opened_file|ide_selection|tool_result|tool_response|'
         'command-name|command-message|command-args|skill|skills_instructions|'
         'subagent_notification|teammate-message|task-notification|user_instructions|'
         'mode_notice')
_WRAPPER = re.compile(r'<(' + _TAGS + r')(?=[\s>])[^>]*>.*?</\1\s*>', re.I | re.S)
_NOISE = re.compile(r'^(?:# AGENTS\.md instructions for |# (?:project |repo )?instructions for |'
                    r'Base directory for this skill:|This session is being continued from |'
                    r'You are being returned to |<command-|<local-command-|<system-reminder|'
                    r'<skill[ >]|<turn_aborted>|<environment_context>|<subagent_notification|'
                    r'\[tool_result\]|\[Request interrupted by user|<task-notification|'
                    r'<user_instructions>|<permissions instructions|<INSTRUCTIONS>|'
                    r'<system_instruction>|<teammate-message)', re.I)
_SECRET = re.compile(r'(?i)\b(?:sk-[\w-]{16,}|gh[pousr]_[\w-]{18,}|'
                     r'bearer\s+[\w/+=.-]{12,}|(?:api[_-]?key|access[_-]?token|password|'
                     r'secret[_-]?key)\s*[:=]\s*["\x27]?[^\s,;]{5,})')


def clean(value):
    if isinstance(value, list):
        value = '\n'.join(p['text'] for p in value if isinstance(p, dict)
                          and p.get('type', 'text') in ('text', 'input_text', 'Text', 'InputText')
                          and not machine(p) and isinstance(p.get('text'), str))
    if not isinstance(value, str):
        return ''
    text = value.strip()
    if text.startswith('<command-message>') or text.startswith('<command-name>'):
        args = re.search(r'<command-args>(.*?)</command-args>', text, re.S)
        if not args or 'task-handoff' not in text.split('<command-args>', 1)[0]:
            return ''
        text = args.group(1).strip()
    text = _WRAPPER.sub('', text).strip()
    if _NOISE.match(text):
        return ''
    text = re.sub(r'^[/\$]task-handoff(?:\s+|$)', '', text, flags=re.I)
    text = re.sub(r'</?(?:task|feedback|user_query|user_message|answer|user_input)(?:\s[^>]*)?>', '', text, flags=re.I)
    text = re.sub(r'[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]', '', text)
    return _SECRET.sub('[已遮盖]', text).strip()


_RESUME = re.compile(
    r'^(?:请你|请|麻烦|帮我|那|好[的吧]?|现在)?(?:继续|接着|接上|恢复|接续|续接|接手|延续|从上次继续)')
_FILLER = re.compile(
    r'上一步|上一个|剩余|上次|上回|上一|刚才|之前|前面|昨天|会话|那个|进度|项目|任务|工作|开发|'
    r'内容|未完成|没做完|中断|上文|往下|吧|一下|帮我|还|没|把|的|我|并|先|按照|按|最新|'
    r'修改过|修改|改过|确认|要求|需求|处理|完成|剩下|步骤|执行|接着|做下去|做完|做|完|干|写|跑|测试')


def vague(t):
    if len(t) > 120:
        return False
    compact = re.sub(r'[\s。.!！?？,，、:：~～]+', '', t.lower())
    prefix = _RESUME.match(compact)
    if prefix:
        return not _FILLER.sub('', compact[prefix.end():])
    return not compact or bool(re.fullmatch(
        r'(?:please)?(?:continue|resume|carryon|keepgoing|pickup)(?:the|my|our|last|previous|prior|this|'
        r'session|task|project|work|from|where|we|you|leftoff|off|please|coding|development)*'
        r'|好[的吧]?|可以|收到|嗯+|ok(?:ay)?|yes|goon|goahead|下一步|没问题', compact))


@dataclass
class Turn:
    text: str
    time: float
    number: int
    session: str


@dataclass
class Session:
    source: str
    native: str
    fallback: float
    turns: list = field(default_factory=list)
    approximate: bool = False

    @property
    def key(self):
        return self.source + ':' + sha256(str(self.native).encode()).hexdigest()[:12]

    @property
    def when(self):
        return self.turns[-1].time if self.turns else self.fallback

    def add(self, content, timestamp=None):
        text = clean(content)
        if not text:
            return
        if vague(text) and not (self.turns and re.fullmatch(
                r'可以|好[的吧]?|没问题|是的|ok(?:ay)?|yes', text.strip(' 。.！!'), re.I)):
            return
        ts = instant(timestamp)
        self.approximate |= not bool(ts)
        self.turns.append(Turn(text, ts or self.fallback, len(self.turns) + 1, self.key))


def document(path):
    if not path.is_file() or path.stat().st_size > MAX_DOCUMENT:
        raise ValueError('JSON 超出 32 MiB 或路径不是普通文件')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def lines(path, warn, header=False):
    with path.open('rb') as stream:
        n = 0
        while True:
            line = stream.readline(MAX_LINE + 1)
            if not line:
                break
            n += 1
            if header and n > 32:
                break
            if len(line) > MAX_LINE:
                while line and not line.endswith(b'\n'):
                    line = stream.readline(MAX_LINE)
                warn('跳过超过 8 MiB 的日志行')
                continue
            if line.strip():
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        yield obj
                    elif isinstance(obj, str):
                        yield {'role': 'user', 'content': obj}
                except (ValueError, UnicodeError, RecursionError):
                    warn('有不完整或无法解析的日志行，已跳过')


@contextmanager
def readonly(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError('不是本地数据库')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True,
                                 timeout=0.25)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        yield db


def obj(v):
    if isinstance(v, str):
        v = json.loads(v)
    return v if isinstance(v, dict) else {}


def timestamp(d):
    return next((d[k] for k in ('timestamp', 'ts', 'created_at', 'time_created', 'sentAtMs',
                'createdAt', 'time') if d.get(k)), None)


def home(var, default):
    return Path(os.environ.get(var) or Path.home() / default).expanduser().resolve()
