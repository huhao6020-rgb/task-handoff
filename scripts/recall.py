"""Print traceable extracts from a UTF-8 JSON transcript, entirely offline."""
import argparse
import json
import re
import sys
from pathlib import Path

from evidence import Index

REVISION = re.compile(
    r'撤回|撤销|撤掉|收回|作废|取消之前|改为|改成|变更为|改主意|替换|不再|最终确定|确定为|维持原|保持不变'
)
HEADER = '\n以下是可能涉及确认、变更或撤回的用户原话，按时间排列。按最新明确决定执行，提案和提问不自动生效。\n'


def retrieve(index, names, query, revisions=False):
    """Return the same evidence as the direct or quotation arm of the paired evaluation."""
    timeline = index.render(index.timelines(names))
    detail = index.render(index.details(query))
    result = ('按议题检索的用户原话，按时间排序\n' + timeline +
              '\n按当前委托回查的历史原话节选\n' + detail)
    if revisions:
        hits = [p for p in index.docs if REVISION.search(p.content)]
        if hits:
            result += HEADER + index.render(hits)
    return result


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(part['text'] for part in content
                         if isinstance(part, dict) and isinstance(part.get('text'), str))
    return ''


def user_texts(data):
    if isinstance(data, dict):
        data = data.get('messages')
    if not isinstance(data, list):
        raise ValueError('日志需为消息数组或包含 messages 数组的 JSON 对象')
    texts = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        if entry.get('role') == 'user':
            texts.append(text_of(entry.get('content')))
        elif 'role' not in entry and isinstance(entry.get('user'), str):
            texts.append(entry['user'])
    if not any(s.strip() for s in texts):
        raise ValueError('找不到可读取的用户文本')
    return texts


def main():
    parser = argparse.ArgumentParser(description='按事项与当前任务从用户消息回查原文')
    parser.add_argument('transcript', type=Path)
    parser.add_argument('--subject', action='append', default=[], help='可重复传入事项全称或别名')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--task', type=Path, help='读取当前委托文本，按实验中的直接 BM25 方式检索')
    mode.add_argument('--query', default='', help='与 --subject 一起使用，按关键词补查具体问题')
    parser.add_argument('--revisions', action='store_true', help='与 --task 一起使用，按原文顺序附加变更候选')
    args = parser.parse_args()
    names = [s.strip() for s in args.subject if s.strip()]
    if not names and not args.task:
        parser.error('请用 --task 提供委托文件，或用 --subject 提供有效事项名')
    if args.revisions and not args.task:
        parser.error('--revisions 需要与 --task 一起使用')
    try:
        texts = user_texts(json.loads(args.transcript.read_text(encoding='utf-8')))
        if args.task:
            task = args.task.read_text(encoding='utf-8')
            if not task.strip():
                raise ValueError('请在委托文件中写入当前任务')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    index = Index(texts)
    if args.task:
        evidence = retrieve(index, names, task, revisions=args.revisions)
        if '[用户第' not in evidence.split(HEADER, 1)[0]:
            print('BM25 未命中原话。请补充事项名或写明具体的委托，再核对原始对话。', file=sys.stderr)
        print(evidence)
        return
    evidence = index.render(index.timelines(names))
    hits = index.details(args.query) if args.query else set()
    if args.query and not hits:
        hits = set(index.rank(args.query)[:5])
    details = index.render(hits)
    print('用户原话，按时间排序')
    print(evidence or '未匹配到事项原文')
    if args.query:
        print('\n与当前问题相关的用户原话')
        print(details or '没有匹配片段，请核对提问中的关键词和原话用词。')


if __name__ == '__main__':
    main()
