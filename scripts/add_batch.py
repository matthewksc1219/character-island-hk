#!/usr/bin/env python3
"""字島大冒險自動加字管線：每批 5 Level / 60 字。
來源：data-src/stage1.txt、stage2.txt（階段歸屬整理清單）、
data-src/dict.json（粵拼 rime-cantonese CC BY 4.0、拼音 pinyin-data、
配詞 rime 詞庫 + CC-CEDICT CC BY-SA 4.0 衍生整理）、
Hanzi Writer data 2.0.1 medians（Arphic Public License，固定版本下載校驗）。
查唔到筆順／配詞／讀音嘅字入 data-src/pending.txt 待核，唔估唔硬上。
用法：python3 scripts/add_batch.py [--dry-run] [--batch 60]
輸出最後一行 JSON summary；無新字時 {"added":0,...}。
"""
import argparse, hashlib, json, math, os, re, subprocess, sys, tarfile, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HANZI_URL = "https://registry.npmjs.org/hanzi-writer-data/-/hanzi-writer-data-2.0.1.tgz"
HANZI_SHA256 = "72baf3d82b114e60d6e40ea05f24d2262a05cd39d544e2f322ba2fceb7beff15"

def hanzi_dir():
    env = os.environ.get("HANZI_DIR")
    if env and os.path.isdir(env):
        return env
    dest = "/tmp/hanzi-writer-data"
    if not os.path.isdir(os.path.join(dest, "package")):
        tgz = "/tmp/hanzi-writer-data-2.0.1.tgz"
        urllib.request.urlretrieve(HANZI_URL, tgz)
        digest = hashlib.sha256(open(tgz, "rb").read()).hexdigest()
        if digest != HANZI_SHA256:
            sys.exit(f"hanzi-writer-data sha256 mismatch: {digest}")
        os.makedirs(dest, exist_ok=True)
        with tarfile.open(tgz) as t:
            t.extractall(dest, filter="data")
    return os.path.join(dest, "package")

def rdp(pts, eps):
    if len(pts) <= 2:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    dmax, idx = 0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * pts[i][0] - dx * pts[i][1] + b[0] * a[1] - b[1] * a[0]) / L if L else math.hypot(pts[i][0] - a[0], pts[i][1] - a[1])
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return rdp(pts[:idx + 1], eps)[:-1] + rdp(pts[idx:], eps)
    return [a, b]

def convert(med):
    pts = rdp([tuple(p) for p in med], 28)
    out = [[round(60 + 0.88 * x), round(852 - 0.88 * y)] for x, y in pts]
    ded = [out[0]]
    for p in out[1:]:
        if p != ded[-1]:
            ded.append(p)
    if len(ded) == 1:
        ded.append([ded[0][0] + 30, ded[0][1] + 30])
    return ded

def stroke_name(pts):
    """按幾何形狀估筆畫名（顯示用，逐批人手抽查修正）。"""
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    # 彎折：中途方向大轉
    bends = 0
    for i in range(1, len(pts) - 1):
        v1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        a1, a2 = math.atan2(v1[1], v1[0]), math.atan2(v2[1], v2[0])
        if abs((a2 - a1 + math.pi) % (2 * math.pi) - math.pi) > 1.2:
            bends += 1
    if length < 160 and bends == 0:
        return "點"
    if bends >= 1 and abs(dx) > 60 and abs(dy) > 60:
        return "折"
    if abs(dx) >= abs(dy) * 1.6:
        return "提" if dy < -40 else "橫"
    if abs(dy) >= abs(dx) * 1.6:
        return "豎"
    return "撇" if dx < 0 else "捺"

TONE = {
    'a': 'āáǎàa', 'e': 'ēéěèe', 'i': 'īíǐìi', 'o': 'ōóǒòo',
    'u': 'ūúǔùu', 'ü': 'ǖǘǚǜü',
}
def numbered_to_tone(syl):
    m = re.match(r'^([a-zü:]+)([1-5])$', syl.lower().replace('u:', 'ü').replace('v', 'ü'))
    if not m:
        return syl
    body, tone = m.group(1), int(m.group(2))
    if tone == 5:
        return body
    for v in 'aoe':
        if v in body:
            return body.replace(v, TONE[v][tone - 1], 1)
    if 'iu' in body:
        return body.replace('u', TONE['u'][tone - 1], 1)
    if 'ui' in body:
        return body.replace('i', TONE['i'][tone - 1], 1)
    for v in 'iuü':
        if v in body:
            return body.replace(v, TONE[v][tone - 1], 1)
    return body

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--batch', type=int, default=60)
    args = ap.parse_args()

    index = json.load(open(f'{ROOT}/data/index.json', encoding='utf-8'))
    dictionary = json.load(open(f'{ROOT}/data-src/dict.json', encoding='utf-8'))
    have = {c['ch'] for c in index['chars']}
    pending_path = f'{ROOT}/data-src/pending.txt'
    pending = {}
    if os.path.exists(pending_path):
        for line in open(pending_path, encoding='utf-8'):
            if '\t' in line:
                ch, reason = line.rstrip('\n').split('\t', 1)
                pending[ch] = reason
    hz = hanzi_dir()

    def medians(ch):
        p = os.path.join(hz, ch + '.json')
        if not os.path.exists(p):
            return None
        return json.load(open(p, encoding='utf-8'))['medians']

    # 揀階段：第一階段未加晒先加第一階段，之後自動接第二階段
    stage = None
    remaining = []
    for st in (1, 2):
        lst = list(open(f'{ROOT}/data-src/stage{st}.txt', encoding='utf-8').read().strip())
        rem = [c for c in lst if c not in have and c not in pending]
        if rem:
            stage, remaining = st, rem
            break
    if stage is None:
        print(json.dumps({"added": 0, "reason": "all done", "pending": len(pending)}, ensure_ascii=False))
        return

    # 排序：筆畫數由少至多（冷門低筆畫字補回），同筆畫跟字表次序
    scored = []
    new_pending = {}
    for order, ch in enumerate(remaining):
        med = medians(ch)
        d = dictionary.get(ch, {})
        if med is None:
            new_pending[ch] = '無筆順資料（異體字）'
        elif not d.get('jyut') or not d.get('pin'):
            new_pending[ch] = '缺讀音'
        elif not d.get('words'):
            new_pending[ch] = '缺配詞'
        else:
            scored.append((len(med), order, ch))
    scored.sort()
    batch = scored[:args.batch]
    if not batch:
        # 全部剩餘都係待核：記錄後視為呢個階段完成，下一輪接下一階段
        if new_pending and not args.dry_run:
            pending.update(new_pending)
            with open(pending_path, 'w', encoding='utf-8') as f:
                for ch, r in sorted(pending.items()):
                    f.write(f'{ch}\t{r}\n')
        print(json.dumps({"added": 0, "stage": stage, "pending_new": len(new_pending)}, ensure_ascii=False))
        return

    levels_key = f'stage{stage}Levels'
    chars_key = f'stage{stage}Chars'
    next_level = index.get(levels_key, 0) + 1
    new_meta = []
    level_strokes = {}
    for i, (n, order, ch) in enumerate(batch):
        lv = next_level + i // 12
        d = dictionary[ch]
        stage_chars = set()
        for st in (1, 2):
            stage_chars |= set(open(f'{ROOT}/data-src/stage{st}.txt', encoding='utf-8').read().strip())
        def word_score(w):
            word, wj, pos, wp = w
            score = 0
            if pos == 0: score += 3
            if len(word) == 2: score += 2
            if wp: score += 3  # CC-CEDICT 收錄
            if wj: score += 1  # rime 詞庫收錄
            if wj and len(wj.split()) > pos and d['jyut'] and wj.split()[pos] == d['jyut'][0]: score += 2
            score += 2 * sum(1 for c in word if c in stage_chars)
            score += 1 * sum(1 for c in word if c in have)
            return score
        word, word_jyut, pos, word_pin = max(d['words'], key=word_score)
        jyut = word_jyut.split()[pos] if word_jyut and len(word_jyut.split()) > pos else d['jyut'][0]
        pin = d['pin'][0]
        if word_pin and len(word_pin.split()) > pos:
            cand = numbered_to_tone(word_pin.split()[pos])
            if cand:
                pin = cand
        strokes = [{"name": stroke_name(convert(m)), "pts": convert(m)} for m in medians(ch)]
        level_strokes.setdefault(lv, {})[ch] = strokes
        new_meta.append({"ch": ch, "jyut": jyut, "pin": pin, "word": word,
                         "level": lv, "stage": stage, "n": n})

    total_stage = index.get(chars_key, 0) + len(new_meta)
    total_levels = next_level + (len(new_meta) - 1) // 12
    # 版本：每批 minor +1
    ver = index.get('version', '0.5.0').split('.')
    new_version = f"{ver[0]}.{int(ver[1]) + 1}.0"
    summary = {"added": len(new_meta), "stage": stage,
               "levels": f"{next_level}-{total_levels}",
               "stage_chars": total_stage, "version": new_version,
               "chars": ''.join(c['ch'] for c in new_meta),
               "pending_new": len(new_pending), "dry_run": args.dry_run}
    if args.dry_run:
        print(json.dumps(summary, ensure_ascii=False))
        return

    for lv, strokes in level_strokes.items():
        json.dump(strokes, open(f'{ROOT}/data/s{stage}-level-{lv}.json', 'w', encoding='utf-8'),
                  ensure_ascii=False, separators=(',', ':'))
    index['chars'] += new_meta
    index[levels_key] = total_levels
    index[chars_key] = total_stage
    index.setdefault('stage2Levels', 0)
    index.setdefault('stage2Chars', 0)
    index['version'] = new_version
    json.dump(index, open(f'{ROOT}/data/index.json', 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    json.dump({"version": new_version, "name": "字島大冒險 Character Island HK"},
              open(f'{ROOT}/version.json', 'w', encoding='utf-8'), ensure_ascii=False)
    if new_pending:
        pending.update(new_pending)
        with open(pending_path, 'w', encoding='utf-8') as f:
            for ch, r in sorted(pending.items()):
                f.write(f'{ch}\t{r}\n')
    # README / index.html 字數講法（第一階段為主，第二階段開始後加註）
    s1c, s1l = index.get('stage1Chars', 0), index.get('stage1Levels', 0)
    s2c, s2l = index.get('stage2Chars', 0), index.get('stage2Levels', 0)
    for path in (f'{ROOT}/README.md', f'{ROOT}/index.html'):
        s = open(path, encoding='utf-8').read()
        s = re.sub(r'第一階段・\d+ 字', f'第一階段・{s1c} 字', s)
        s = re.sub(r'第一學習階段而家有 \d+ 個 Level、共 \d+ 個字',
                   f'第一學習階段而家有 {s1l} 個 Level、共 {s1c} 個字', s)
        s = re.sub(r'\d+ 個 Level 小島、共 \d+ 個字', f'{s1l} 個 Level 小島、共 {s1c} 個字', s)
        s = re.sub(r'- \d+ 字參考教育局', f'- {s1c} 字參考教育局', s)
        s = re.sub(r'## v[\d.]+ 內容', f'## v{new_version} 內容', s)
        if s2c:
            s = re.sub(r'第二學習階段（小四至小六）而家係「即將推出」預告，逐批核實好先放字',
                       f'第二學習階段（小四至小六）{s2l} 個 Level、共 {s2c} 個字，逐批加緊', s)
        open(path, 'w', encoding='utf-8').write(s)
    # 每批 diff 抽查清單（三成，俾其他 Muse 獨立 QC）
    sample = new_meta[::3]
    with open(f'{ROOT}/docs/qc-sample-latest.md', 'w', encoding='utf-8') as f:
        f.write(f"# 自動加字抽查清單 v{new_version}（第{stage}階段 Level {next_level}-{total_levels}，抽查 {len(sample)}/{len(new_meta)} 字）\n\n")
        f.write("逐項核：粵拼、拼音、多音字按配詞、配詞常用繁體、筆順香港寫法。\n\n")
        for c in sample:
            f.write(f"- {c['ch']}（Level {c['level']}）粵拼 {c['jyut']}／拼音 {c['pin']}／配詞 {c['word']}／{c['n']} 筆\n")
    # 預錄讀音：新字兩邊都要生成（廣東話真廣東話聲、普通話真普通話聲），
    # 生成服務唔可用就停低報錯，唔出冇聲批次（workflow 呢步 fail 就唔 commit）
    gen = subprocess.run([sys.executable, f'{ROOT}/scripts/gen_audio.py',
                          '--chars', ''.join(c['ch'] for c in new_meta)],
                         capture_output=True, text=True)
    print(gen.stdout, file=sys.stderr)
    if gen.returncode != 0:
        print(gen.stderr, file=sys.stderr)
        sys.exit('預錄讀音生成失敗，停低唔出呢批')
    print(json.dumps(summary, ensure_ascii=False))

if __name__ == '__main__':
    main()
