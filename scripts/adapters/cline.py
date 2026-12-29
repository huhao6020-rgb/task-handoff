import os
import sys
from pathlib import Path
from . import (ERRORS, Session, belongs, document, home, instant, local,
               readonly, timestamp)
from .logs import parse


def cli(base, root, warn):
    database = base / 'db/sessions.db'
    if not local(database, base):
        return
    with readonly(database) as db:
        fields = {c[1] for c in db.execute('PRAGMA table_info(sessions)')}
        keys = ['session_id', 'cwd', 'messages_path'] + sorted(fields & {'workspace_root',
                'updated_at', 'parent_session_id', 'is_subagent'})
        for row in db.execute('SELECT ' + ','.join(keys) + ' FROM sessions'):
            row = dict(row)
            if row.get('parent_session_id') or row.get('is_subagent') or not row.get('messages_path'):
                continue
            if not belongs(row['cwd'] or row.get('workspace_root'), root):
                continue
            try:
                path = base / row['messages_path']
                if not local(path, base) or path.suffix != '.json':
                    warn('Cline 消息文件不在数据目录内或已不可用')
                    continue
                data = document(path)
                rows = data['messages'] if isinstance(data, dict) else data
                if not isinstance(rows, list):
                    raise ValueError()
                yield parse(rows, 'cline', str(row['session_id']), instant(row.get('updated_at'),
                            path.stat().st_mtime), warn, root)
            except ERRORS:
                warn('Cline 消息格式无法识别')


def ide(base, root, warn):
    # The extension may keep the workspace only in the task history index.
    dirs = {}
    for name in ('state/taskHistory.json', 'taskHistory.json', 'state/task_history.json'):
        path = base / name
        if local(path, base):
            try:
                history = document(path)
                if isinstance(history, dict):
                    history = history.get('taskHistory', history.get('tasks', []))
                for task in history:
                    if isinstance(task, dict):
                        dirs[str(task.get('id'))] = task.get('cwd') or task.get('workspaceRoot')
            except ERRORS:
                warn('Cline IDE 任务索引不可用')
    tasks = base / 'tasks'
    if not tasks.is_dir() or tasks.is_symlink():
        return
    for folder in tasks.iterdir():
        if not folder.is_dir() or folder.is_symlink():
            continue
        try:
            location = dirs.get(folder.name)
            for name in ('task_metadata.json', 'taskMetadata.json', 'metadata.json'):
                path = folder / name
                if local(path, base):
                    meta = document(path)
                    if isinstance(meta, dict):
                        location = meta.get('cwd') or meta.get('workspaceRoot') or location
            if not belongs(location, root):
                if not location:
                    warn('Cline IDE 有任务缺少项目路径，已跳过')
                continue
            path = folder / 'ui_messages.json'
            if local(path, base):
                s = Session('cline', folder.name, path.stat().st_mtime)
                for i, row in enumerate(document(path)):
                    if isinstance(row, dict) and row.get('type') == 'say' and (
                        row.get('say') == 'user_feedback' or (i == 0 and row.get('say') in ('text','task'))):
                        s.add(row.get('text'), timestamp(row))
                if s.turns:
                    yield s
                    continue
            path = folder / 'api_conversation_history.json'
            if local(path, base):
                yield parse(document(path), 'cline', folder.name, path.stat().st_mtime, warn, root)
        except ERRORS:
            warn('Cline IDE 消息格式无法识别')


def discover(root, warn):
    base = home('CLINE_DIR', '.cline') / 'data'
    try:
        yield from cli(base, root, warn)
    except ERRORS:
        warn('Cline 数据库忙或结构不兼容')
    if sys.platform == 'darwin':
        appdata = Path.home() / 'Library/Application Support'
    elif os.name == 'nt':
        appdata = home('APPDATA', 'AppData/Roaming')
    else:
        appdata = home('XDG_CONFIG_HOME', '.config')
    for folder in (base, appdata / 'Code/User/globalStorage/saoudrizwan.claude-dev'):
        yield from ide(folder, root, warn)
