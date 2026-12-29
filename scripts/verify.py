"""离线验证短例，核对两套评分并汇总 12 个任务的结果。仅使用 Python 标准库。"""
from pathlib import Path
import os
import csv
import subprocess
import sys
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]


def example(*opts):
    cmd = [sys.executable, '-B', 'scripts/recall.py', 'examples/transcript.json',
           '--task', 'examples/task.txt', *opts]
    return subprocess.check_output(cmd, cwd=ROOT, encoding='utf-8',
                                   env=dict(os.environ, PYTHONIOENCODING='utf-8'))


def show(label, rows):
    n = len(rows)
    k = sum(int(r['通过']) for r in rows)
    post = sum(int(r['续接token']) for r in rows)
    total = sum(int(r['全程token']) for r in rows)
    calls = sum(int(r['续接调用']) for r in rows)
    unit = f'{post/k:,.0f}' if k else '无通过'
    print(f'{label}  {k}/{n} ({k/n:.1%})  {post/n:,.0f}  {total/n:,.0f}  {post:,}  {unit}  {calls}')


def main():
    base, extra = example(), example('--revisions')
    assert '保留 21 天' in base and '改成 7 天' not in base and '改为 9 天' not in base
    assert extra.startswith(base) and '改成 7 天' in extra and '改为 9 天' in extra
    print('短例通过。「直接 BM25」返回第 1 轮，「补查变更」还返回第 2、3 轮。')
    with (ROOT / 'examples/trials.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))

    with (ROOT / 'examples/rescore.csv').open(encoding='utf-8-sig', newline='') as f:
        revised = {(r['任务'], r['场景'], r['方法'], int(r['重复序号'])):r for r in csv.DictReader(f)}
    assert len(revised) == len(rows)
    groups = defaultdict(list)
    seen = set()
    cases = {r['任务'] for r in rows}
    assert len(rows) == 396 and len(cases) == 12
    for r in rows:
        case, mode, method = (r[k] for k in ('任务', '场景', '方法'))
        key = (case, mode, method, int(r['重复序号']))
        assert key not in seen
        seen.add(key)
        checks = ['最终结果','早先约定'] + (['试做','按新要求试做'] if mode=='计划交接' else ['新建文件'])
        assert all(r[k] in ('0','1') for k in checks)
        assert int(r['通过']) == int(all(int(r[k]) for k in checks)), r
        assert int(r['全程token']) >= int(r['续接token']) > 0
        item = revised[key]
        assert r['通过'] == item['原通过'] and r['新建文件'] == item['新建操作正确']
        assert all(item[k] in ('0','1') for k in ('业务正确','历史题正确','格式正确','仅放宽格式后通过','再接受等价表述后通过'))
        passed = int(item['业务正确']=='1' and item['历史题正确']=='1' and r['新建文件']!='0')
        assert int(r['通过']) <= int(item['仅放宽格式后通过']) <= passed == int(item['再接受等价表述后通过'])
        r['通过'] = str(passed)
        groups[mode,method].append(r)
    assert len(groups)==13
    print('按重评结果统计，格式单列。')
    print('场景 / 方法  通过次数/总次数  平均续接  平均全程  续接合计  每通过一次平均用量  续接调用次数')
    for (mode,method), data in sorted(groups.items()):
        n = {'计划交接':3,'写入前恢复':2}[mode]
        assert {(r['任务'],int(r['重复序号'])) for r in data} == {(c,i) for c in cases for i in range(1,n+1)}
        show(mode+' / '+method, data)
    methods = ['直接 BM25','补查变更']
    for m in methods:
        show('合计 / '+m, [r for r in rows if r['方法']==m])
    print('每项各试 5 次，左侧是「直接 BM25」，右侧是「补查变更」。')
    for case in sorted(cases):
        print(case, *[sum(int(r['通过']) for r in rows if r['任务']==case and r['方法']==m) for m in methods])


if __name__=='__main__':
    main()
