from . import ERRORS, home, local
from .logs import rollout


def discover(root, warn):
    base = home('CODEX_HOME', '.codex') / 'sessions'
    if not base.is_dir():
        return
    for path in base.rglob('*.jsonl'):
        if local(path, base):
            try:
                yield rollout(path, 'codex', root, warn)
            except ERRORS:
                warn('Codex rollout 读取失败')
