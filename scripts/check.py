#!/usr/bin/env python3
"""自動檢查閘：fail 就唔 commit。重複字、缺讀音/配詞/筆順、筆畫異常、
JSON 結構、index 對賬、私隱密鑰掃描。"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
errors = []

index = json.load(open(f'{ROOT}/data/index.json', encoding='utf-8'))
chars = index['chars']
seen = set()
for c in chars:
    if c['ch'] in seen:
        errors.append(f"重複字 {c['ch']}")
    seen.add(c['ch'])
    for k in ('jyut', 'pin', 'word'):
        if not c.get(k):
            errors.append(f"{c['ch']} 缺 {k}")
    if not (1 <= c['n'] <= 30):
        errors.append(f"{c['ch']} 筆畫數異常 {c['n']}")
for st in (1, 2):
    lst = [c for c in chars if c.get('stage', 1) == st]
    if index.get(f'stage{st}Chars', 0) != len(lst):
        errors.append(f"stage{st}Chars 對賬唔啱 {index.get(f'stage{st}Chars')} vs {len(lst)}")
    levels = sorted({c['level'] for c in lst})
    if index.get(f'stage{st}Levels', 0) != (max(levels) if levels else 0):
        errors.append(f"stage{st}Levels 對賬唔啱")
    for lv in levels:
        p = f'{ROOT}/data/s{st}-level-{lv}.json'
        if not os.path.exists(p):
            errors.append(f"缺筆順檔 s{st}-level-{lv}.json")
            continue
        strokes = json.load(open(p, encoding='utf-8'))
        expect = {c['ch'] for c in lst if c['level'] == lv}
        if set(strokes) != expect:
            errors.append(f"s{st}-level-{lv} 字集唔對賬")
        for c in lst:
            if c['level'] == lv and len(strokes.get(c['ch'], [])) != c['n']:
                errors.append(f"{c['ch']} 筆順筆數唔啱")
        if len(expect) > 12:
            errors.append(f"s{st}-level-{lv} 多過 12 字")

# Diana QC 規則：多音字按配詞、rime 精確對、配詞含字＋繁體、篩簡體用詞
dictionary = json.load(open(f'{ROOT}/data-src/dict.json', encoding='utf-8'))
for c in chars:
    if c['ch'] not in c['word']:
        errors.append(f"{c['ch']} 配詞「{c['word']}」唔含嗰個字")
    SHORT = set('这国时现过还进远运达选边连迟适么个为专业东车马龙书长门问间关开听见说话语读谁谢识让认讲许论设访证评词试诚诗询该详误课调谈请')
    bad = [ch for ch in c['word'] if ch in SHORT]
    if bad:
        errors.append(f"{c['ch']} 配詞「{c['word']}」疑似簡體字 {bad}")
    d = dictionary.get(c['ch'])
    if d:
        if c['jyut'] not in d['jyut']:
            errors.append(f"{c['ch']} 粵拼 {c['jyut']} rime 精確對唔中，停低人手核")
        if c['pin'] not in d['pin']:
            # 拼音可由配詞 CC-CEDICT 讀音得出，唔喺單字表就人手核
            errors.append(f"{c['ch']} 拼音 {c['pin']} 單字表對唔中，停低人手核")

# 預錄讀音閘：每字兩條音檔齊、大小合理、係 mp3
for c in chars:
    for kind in ('yue', 'put'):
        p = f"{ROOT}/audio/{kind}/{ord(c['ch']):04x}.mp3"
        if not os.path.exists(p):
            errors.append(f"{c['ch']} 缺預錄{kind}音檔")
            continue
        size = os.path.getsize(p)
        if not (2000 < size < 80000):
            errors.append(f"{c['ch']} 預錄{kind}音檔大小異常 {size}")
        head = open(p, 'rb').read(3)
        if head != b'ID3' and not (head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
            errors.append(f"{c['ch']} 預錄{kind}音檔唔係 mp3")

secret_re = re.compile(r'ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{32,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----')
for base, _, files in os.walk(ROOT):
    if '.git' in base:
        continue
    files = [f for f in files if not f.endswith('.mp3')]
    for fn in files:
        p = os.path.join(base, fn)
        try:
            text = open(p, encoding='utf-8').read()
        except (UnicodeDecodeError, IsADirectoryError):
            continue
        if secret_re.search(text):
            errors.append(f"疑似密鑰：{os.path.relpath(p, ROOT)}")

if errors:
    print("CHECK FAIL")
    for e in errors[:50]:
        print("-", e)
    sys.exit(1)
print(f"CHECK PASS: {len(chars)} 字，stage1 {index.get('stage1Chars',0)}／{index.get('stage1Levels',0)} Level，"
      f"stage2 {index.get('stage2Chars',0)}／{index.get('stage2Levels',0)} Level，version {index.get('version')}")
