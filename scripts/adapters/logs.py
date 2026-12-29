"""JSON/JSONL parsing shared by the file protocol and native rollouts."""
from collections import Counter
from . import (ERRORS, Session, belongs, clean, document, lines, machine, obj, timestamp)


def extract(d, mode):
    if machine(d):
        return None
    t = d.get('type')
    if t in ('event_msg', 'response_item', 'item_completed', 'user_message'):
        payload = obj(d.get('payload') or d)
        if machine(payload):
            return None
        kind = payload.get('type')
        if kind == 'user_message':
            return 3, payload.get('message') or payload.get('text')
        if kind == 'item_completed':
            item = obj(payload.get('item'))
            if item.get('type') in ('UserMessage', 'userMessage', 'user_message') and not machine(item):
                return 2, item.get('content')
            return None
        if kind == 'message' and payload.get('role') == 'user':
            return 1, payload.get('content')
        return None
    if mode == 'codex':
        return None
    if d.get('role') not in (None, 'user') or t in ('tool_result', 'tool', 'assistant', 'system'):
        return None
    if t == 'user' and isinstance(d.get('message'), dict):
        m = d['message']
        if not machine(m) and m.get('role', 'user') == 'user':
            return 0, m.get('content')
        return None
    if mode == 'claude' and t != 'user':
        return None
    if d.get('role') == 'user' or t == 'user':
        return 0, d.get('content', d.get('text', d.get('message')))
    if isinstance(d.get('user'), str):
        return 0, d['user']
    return None


def parse(rows, source, native, fallback, warn, root=None):
    # One user turn may be logged in multiple formats. Pair occurrences, so
    # a schema transition cannot discard unique later corrections.
    seen, preferred, entries = Counter(), {}, []
    session = Session(source, native, fallback)
    for row in rows:
        if isinstance(row, str):
            row = {'role': 'user', 'content': row}
        if not isinstance(row, dict):
            continue
        if root and row.get('cwd') and not belongs(row['cwd'], root):
            continue
        try:
            result = extract(row, source)
            if result:
                priority, content = result
                text = clean(content)
                if not text:
                    continue
                seen[priority, text] += 1
                occurrence = (text, seen[priority, text])
                preferred[occurrence] = max(priority, preferred.get(occurrence, -1))
                entries.append((occurrence, priority, timestamp(row)))
        except ERRORS:
            warn(source + ' 有无法解析的消息，已跳过')
    for occurrence, priority, ts in entries:
        if preferred[occurrence] == priority:
            session.add(occurrence[0], ts)
    return session


def external(path, source, warn):
    if not path.is_file():
        raise ValueError('找不到指定的日志文件')
    if path.suffix.lower() in ('.jsonl', '.ndjson'):
        rows = lines(path, warn)
    else:
        try:
            rows = document(path)
        except ValueError:
            if path.suffix.lower() == '.json':
                raise
            rows = lines(path, warn)
        if isinstance(rows, dict):
            rows = rows.get('messages', rows.get('turns', [rows]))
    if isinstance(rows, (str, int, float, bool)) or rows is None:
        raise ValueError('需要 JSON 消息数组或 JSONL')
    return parse(rows, source, str(path.resolve()), path.stat().st_mtime, warn)


def rollout(path, source, root, warn):
    # A directory name alone never proves a project match.
    sid = None
    for row in lines(path, lambda _: None, header=True):
        if source == 'codex':
            if row.get('type') != 'session_meta':
                continue
            meta = obj(row.get('payload'))
            origin = meta.get('source')
            if (isinstance(origin, dict) and 'subagent' in origin) or meta.get('parent_thread_id'):
                return
            sid = meta.get('id') or meta.get('session_id')
        else:
            if not row.get('cwd'):
                continue
            meta = row
            sid = row.get('sessionId')
        if not belongs(meta.get('cwd'), root):
            return
        break
    else:
        return
    return parse(lines(path, warn), source, str(sid or path.stem), path.stat().st_mtime, warn, root)
