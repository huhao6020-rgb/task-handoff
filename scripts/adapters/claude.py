import re
from . import ERRORS, home, local
from .logs import rollout


def discover(root, warn):
    base = home('CLAUDE_CONFIG_DIR', '.claude') / 'projects'
    if not base.is_dir():
        return
    # Include subdirectories of a repo and truncated/hashed directory names.
    prefix = re.sub('[^a-zA-Z0-9]', '-', str(root))[:160].lower()
    for folder in base.iterdir():
        if not folder.is_dir() or folder.is_symlink():
            continue
        if not folder.name.lower().startswith(prefix) and folder.name.startswith('-'):
            # Other encoders may retain underscores or normalize Unicode.
            if not re.sub('[^a-zA-Z0-9]', '-', folder.name).lower().startswith(prefix):
                continue
        for path in folder.glob('*.jsonl'):
            if local(path, base):
                try:
                    yield rollout(path, 'claude', root, warn)
                except ERRORS:
                    warn('Claude Code 日志读取失败')
