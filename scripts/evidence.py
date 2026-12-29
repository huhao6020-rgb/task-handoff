"""Extractive, source-preserving recall over user text. No casebook or grading imports."""
from collections import Counter
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class Passage:
    turn: int
    start: int
    content: str


def features(text):
    for token in re.findall(r'[a-zA-Z][\w.-]*|[0-9]+(?:\.[0-9]+)?%?|[\u4e00-\u9fff]+', text.lower(), flags=re.ASCII):
        if '\u4e00' <= token[0] <= '\u9fff':
            for n in (2, 3):
                for i in range(len(token) - n + 1):
                    yield token[i:i + n]
        else:
            yield token


class Index:
    """Short, quoted spans in source order. Query an entire timeline for each known subject."""
    def __init__(self, texts):
        self.texts = list(texts)
        self.docs = []
        for turn, text in enumerate(self.texts, 1):
            for line in re.finditer(r'[^\n。！？]+[。！？]?', text):
                for offset in range(line.start(), line.end(), 240):
                    content = text[offset:min(line.end(), offset + 240)]
                    if content.strip():
                        self.docs.append(Passage(turn, offset, content))
        self.freq = [Counter(features(p.content)) for p in self.docs]
        self.lengths = [sum(c.values()) for c in self.freq]
        self.avg = sum(self.lengths) / max(1, len(self.docs))
        df = Counter(term for c in self.freq for term in c)
        self.idf = {k: math.log((len(self.docs) + 1) / (v + 0.5)) for k, v in df.items()}

    def rank(self, query):
        terms = set(features(query))
        hits = []
        for i, freqs in enumerate(self.freq):
            common = terms.intersection(freqs)
            if not common:
                continue
            normalizer = 1.2 * (0.4 + 0.6 * self.lengths[i] / max(1, self.avg))
            score = sum(self.idf[k] * freqs[k] * 2.2 / (freqs[k] + normalizer) for k in sorted(common))
            hits.append((score, self.docs[i]))
        return [p for _, p in sorted(hits, key=lambda pair: -pair[0])]

    def timelines(self, subjects):
        found = set()
        for label in subjects:
            ranked = self.rank(label)
            exact = [p for p in ranked if label in p.content]
            # Retain direct mentions across the time range, including superseded statements.
            if len(exact) > 12:
                chronological = sorted(exact, key=lambda p: (p.turn, p.start))
                found.update(chronological[:2] + chronological[-4:] + exact[:6])
            else:
                found.update(exact)
            if len(exact) < 5:
                found.update(ranked[:5])
        return found

    def details(self, request):
        hits = set()
        for line in request.splitlines():
            if line.startswith(('{','[')) or len(line) < 12:
                continue
            # Skip serialized output examples, which would otherwise dominate matching.
            plain = line.split('{', 1)[0]
            if len(plain) < 10:
                continue
            for p in self.rank(plain)[:5]:
                full = self.texts[p.turn - 1]
                start = max(0, p.start - 80)
                end = p.start + len(p.content) + 80
                hits.add(Passage(p.turn, start, full[start:end]))
        return hits

    def render(self, hits):
        merged = []
        for p in sorted(hits, key=lambda x: (x.turn, x.start, len(x.content))):
            if merged and p.turn == merged[-1].turn and p.start <= merged[-1].start + len(merged[-1].content):
                prev = merged.pop()
                end = max(prev.start + len(prev.content), p.start + len(p.content))
                p = Passage(p.turn, prev.start, self.texts[p.turn - 1][prev.start:end])
            assert self.texts[p.turn - 1][p.start:p.start+len(p.content)] == p.content
            merged.append(p)
        return '\n'.join(f'[用户第{p.turn}轮] {p.content}' for p in merged)


def subjects_from_receipt(workspace):
    subjects = {}
    for doc in workspace.values():
        if not isinstance(doc, dict):
            continue
        for name, entry in doc.items():
            if isinstance(entry, dict) and '批注' in entry:
                subject = re.split(r'先采用|采用|应按|首选|使用|[“「]', entry['批注'])[0]
                subjects[name] = re.split(r'[，,：:]', subject)[-1].strip()
    return subjects
