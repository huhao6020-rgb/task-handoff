"""Create a project-scoped handoff only when the user requests a planned handoff."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
from adapters import clean, project

FIELDS = {'task': '任务与交付', 'decision': '最新确认原话', 'state': '核实进度与剩余步骤', 'check': '验收与待确认'}


def save(root, data):
    if not isinstance(data, dict):
        raise ValueError('需要一个 JSON 对象')
    lines = []
    for k, label in FIELDS.items():
        value = data.get(k)
        if not isinstance(value, str) or not value.strip() or len(value) > 1600:
            raise ValueError(k + ' 需要 1 到 1600 字符')
        text = ' '.join(clean(value).splitlines()).strip()
        if not text:
            raise ValueError('无有效文本 ' + k)
        lines.append('**' + label + '**　' + text)
    directory = root / '.handoff'
    if directory.is_symlink():
        raise ValueError('拒绝向符号链接写入')
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.resolve() != directory or not directory.is_dir():
        raise ValueError('交接目录无效')
    dest = directory / 'latest.md'
    if dest.is_symlink():
        raise ValueError('交接文件不能是符号链接')
    fd, tmp = tempfile.mkstemp(dir=directory, prefix='.latest-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fp:
            fp.write('  \n'.join(lines) + '\n')
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return dest


def main():
    p = argparse.ArgumentParser(description='写入项目的 .handoff/latest.md，更新前一份交接单')
    p.add_argument('--cwd', default='.')
    for key, label in FIELDS.items():
        p.add_argument('--' + key, help=label)
    p.add_argument('--stdin', action='store_true', help='从 stdin 读 JSON，字段 task, decision, state, check')
    args = p.parse_args()
    try:
        print(save(project(args.cwd), json.load(sys.stdin) if args.stdin else vars(args)))
    except (ValueError, OSError, RuntimeError) as e:
        p.error(str(e))


if __name__ == '__main__':
    main()
