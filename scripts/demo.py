"""Print a local exercise or check an answer against the fixed demonstration fixture."""
import argparse
import json
from pathlib import Path

from recall import Index, retrieve, user_texts

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def same(value, expected):
    if type(value) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(value) == len(expected) and all(same(a,b) for a,b in zip(value,expected))
    return value == expected

def main():
    parser = argparse.ArgumentParser(description='显示一个接手练习，或检查该练习的 JSON 答案。')
    parser.add_argument('scene', choices=['analysis', 'code', 'prd', 'support'])
    parser.add_argument('--check', type=Path, help='指定待检查的 JSON 答案')
    args = parser.parse_args()
    d = Path(__file__).resolve().parents[1] / 'examples' / args.scene
    if args.check:
        try:
            result = load(args.check)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        expected = load(d / 'expected.json')
        if not isinstance(result, dict):
            parser.error('答案需为 JSON 对象')
        errors = [k for k in expected if k not in result or not same(result[k], expected[k])]
        errors.extend(sorted(set(result) - set(expected)))
        if errors:
            parser.error('请核对这些字段的键名、类型或取值  ' + '、'.join(errors))
        print(f'{args.scene} 练习通过，已核对 {len(expected)} 个字段。')
        return
    task = (d / 'task.txt').read_text(encoding='utf-8').strip()
    index = Index(user_texts(load(d / 'transcript.json')))
    print('当前任务指令', task, sep='\n')
    print('工作材料', json.dumps(load(d / 'material.json'), ensure_ascii=False), sep='\n')
    print(retrieve(index, [], task, revisions=True))
    print('请只按确认生效的决定答复。遇到指代不清或相互矛盾的要求时，回查原轮次。')

if __name__ == '__main__':
    main()
