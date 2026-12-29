"""新会话接手一项任务：找回仍然有效的要求，带上工作材料，调用 GLM 继续。只用 Python 标准库。"""
import argparse
import json
import math
import os
import re
import sys
import urllib.request
from collections import Counter, namedtuple
from pathlib import Path

Span = namedtuple('Span', 'turn start text')  # 第几轮用户发言、起始位置、原话片段
REVISION = re.compile(
    r'撤回|撤销|撤掉|收回|作废|取消之前|改为|改成|变更为|改主意|替换|不再|最终确定|确定为|维持原|保持不变')
HEADER = '\n以下是可能涉及确认、变更或撤回的用户原话，按时间排列。按最新明确决定执行，提案和提问不自动生效。\n'
SYSTEM = (
    '你接手一项进行中的任务，只做用户已经同意的事。\n'
    '用户原话按轮次排列。提问和提案不自动生效，按最新的明确决定执行，保留没有被修改的要求和例外。\n'
    '片段可能不完整，遇到否定、撤回或前后矛盾时以原话为准。\n'
    '工作材料说明当前的实际状态。只返回一个 JSON 对象，不要解释。'
)


def terms(text):
    """英文和数字按整词，中文切成相邻的 2 字、3 字。"""
    pattern = r'[a-zA-Z][\w.-]*|[0-9]+(?:\.[0-9]+)?%?|[\u4e00-\u9fff]+'
    for token in re.findall(pattern, text.lower(), flags=re.ASCII):
        if '\u4e00' <= token[0] <= '\u9fff':
            for n in (2, 3):
                for i in range(len(token) - n + 1):
                    yield token[i:i + n]
        else:
            yield token


class Search:
    """给用户发言建索引：按任务指令做 BM25 检索，另外找出命中变更词的原话。"""

    def __init__(self, texts):
        self.texts = list(texts)
        self.spans = []
        for turn, text in enumerate(self.texts, 1):
            # 按句切开，长句每 240 个字符一段。
            for line in re.finditer(r'[^\n。！？]+[。！？]?', text):
                for offset in range(line.start(), line.end(), 240):
                    part = text[offset:min(line.end(), offset + 240)]
                    if part.strip():
                        self.spans.append(Span(turn, offset, part))
        self.freq = [Counter(terms(span.text)) for span in self.spans]
        self.length = [sum(freq.values()) for freq in self.freq]
        self.avg = sum(self.length) / max(1, len(self.spans))
        df = Counter(term for freq in self.freq for term in freq)
        self.idf = {term: math.log((len(self.spans) + 1) / (count + 0.5)) for term, count in df.items()}

    def rank(self, query):
        """返回得分由高到低的片段。查询词在片段里出现得越多、越少见，得分越高。"""
        wanted = set(terms(query))
        hits = []
        for i, freq in enumerate(self.freq):
            common = wanted.intersection(freq)
            if common:
                norm = 1.2 * (0.4 + 0.6 * self.length[i] / max(1, self.avg))
                score = sum(self.idf[k] * freq[k] * 2.2 / (freq[k] + norm) for k in sorted(common))
                hits.append((score, self.spans[i]))
        return [span for _, span in sorted(hits, key=lambda pair: -pair[0])]

    def by_task(self, task):
        """按任务查：任务指令的每一行各取前 5 段，并向前后各扩 80 个字符。"""
        found = set()
        for line in task.splitlines():
            # 跳过示例输出和太短的行。
            if line.startswith(('{', '[')) or len(line) < 12:
                continue
            plain = line.split('{', 1)[0]
            if len(plain) < 10:
                continue
            for span in self.rank(plain)[:5]:
                start = max(0, span.start - 80)
                end = span.start + len(span.text) + 80
                found.add(Span(span.turn, start, self.texts[span.turn - 1][start:end]))
        return found

    def changed(self):
        """按变更词补查：所有命中变更词的片段。"""
        return {span for span in self.spans if REVISION.search(span.text)}

    def render(self, spans):
        """按轮次和位置排列，合并同一轮里重叠的片段，标上轮号。"""
        merged = []
        for span in sorted(spans, key=lambda s: (s.turn, s.start, len(s.text))):
            last = merged[-1] if merged else None
            if last and last.turn == span.turn and span.start <= last.start + len(last.text):
                end = max(last.start + len(last.text), span.start + len(span.text))
                merged[-1] = Span(last.turn, last.start, self.texts[last.turn - 1][last.start:end])
            else:
                merged.append(span)
        return '\n'.join(f'[用户第{span.turn}轮] {span.text}' for span in merged)


def user_turns(path):
    """读取对话记录，只保留用户发言。接受 role、content 组成的消息数组。"""
    data = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(data, dict):
        data = data.get('messages')
    turns = []
    for message in data:
        if message.get('role') == 'user':
            content = message.get('content')
            if isinstance(content, list):
                content = '\n'.join(part['text'] for part in content if isinstance(part.get('text'), str))
            turns.append(content if isinstance(content, str) else '')
    if not any(turn.strip() for turn in turns):
        sys.exit('对话记录里没有找到用户发言。')
    return turns


def recall(search, task):
    """两次查找的结果合在一起：先按任务查，再附上命中变更词的原话。"""
    text = '按当前委托回查的历史原话节选\n' + search.render(search.by_task(task))
    changed = search.changed()
    if changed:
        text += HEADER + search.render(changed)
    return text


def messages_for(task, evidence, material):
    """组装发给模型的消息：固定规则、这次的任务、工作材料和检索到的原话。"""
    user = (f'当前任务指令\n{task.strip()}\n\n'
            f'工作材料\n{json.dumps(material, ensure_ascii=False)}\n\n'
            f'历史对话里的用户原话\n{evidence}\n\n'
            '请只按确认生效的决定答复。')
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}]


def ask_glm(messages, model):
    """调用智谱开放平台的 OpenAI 兼容接口，返回回答正文和这次调用的 token 数。"""
    key = os.environ.get('GLM_API_KEY')
    if not key:
        sys.exit('请先设置环境变量 GLM_API_KEY，再运行本脚本。')
    base = os.environ.get('GLM_BASE_URL', 'https://open.bigmodel.cn/api/paas/v4')
    body = {'model': model, 'messages': messages, 'thinking': {'type': 'disabled'},
            'response_format': {'type': 'json_object'}, 'temperature': 0.4, 'max_tokens': 1024}
    request = urllib.request.Request(
        base.rstrip('/') + '/chat/completions',
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.load(response)
    usage = result['usage']
    return result['choices'][0]['message']['content'], usage['prompt_tokens'] + usage['completion_tokens']


def check(answer, expected_path):
    """逐项核对答案和参考结果，键名、类型和取值都要一致。"""
    expected = json.loads(expected_path.read_text(encoding='utf-8'))
    try:
        result = json.loads(answer)
    except ValueError:
        return '答案不是合法的 JSON。'
    wrong = [k for k in expected
             if k not in result or type(result[k]) is not type(expected[k]) or result[k] != expected[k]]
    wrong.extend(sorted(set(result) - set(expected)))
    return '核对通过。' if not wrong else '请核对这些字段：' + '、'.join(wrong)


def main():
    parser = argparse.ArgumentParser(description='找回仍然有效的要求，调用 GLM 继续任务')
    parser.add_argument('transcript', type=Path, help='对话记录，role、content 组成的消息数组')
    parser.add_argument('--task', type=Path, required=True, help='这次要做什么')
    parser.add_argument('--material', type=Path, help='工作材料，JSON 对象')
    parser.add_argument('--expected', type=Path, help='参考答案，JSON 对象；提供时逐项核对')
    parser.add_argument('--model', default='glm-5.4')
    args = parser.parse_args()
    task = args.task.read_text(encoding='utf-8').strip()
    material = json.loads(args.material.read_text(encoding='utf-8')) if args.material else {}
    evidence = recall(Search(user_turns(args.transcript)), task)
    print(evidence, end='\n\n')
    answer, tokens = ask_glm(messages_for(task, evidence, material), args.model)
    print(answer)
    print(f'本次调用 {tokens:,} 个 token')
    if args.expected:
        print(check(answer, args.expected))


if __name__ == '__main__':
    main()
