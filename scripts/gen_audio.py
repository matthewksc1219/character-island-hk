#!/usr/bin/env python3
"""預錄讀音生成：每字兩條 mp3「字。配詞。」
廣東話 zh-HK-HiuGaaiNeural（真廣東話聲）、普通話 zh-CN-XiaoxiaoNeural。
唔靠裝置 TTS——裝置冇邊種聲就會靜默用另一種代替（Kenny 真機實證）。
用法：
  python3 scripts/gen_audio.py            # 補齊 data/index.json 全部字缺嘅音檔
  python3 scripts/gen_audio.py --chars 人大  # 只生成指定字（配詞跟 index）
需要 edge-tts（pip install edge-tts）。生成失敗即 exit 1，唔出冇聲批次。
音檔：audio/yue/<字碼hex>.mp3、audio/put/<字碼hex>.mp3（撳掣先載入）。
"""
import argparse, asyncio, json, os, ssl, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICES = {"yue": "zh-HK-HiuGaaiNeural", "put": "zh-CN-XiaoxiaoNeural"}
RATE = "-10%"  # 小朋友聽，慢少少


def audio_path(kind, ch):
    return os.path.join(ROOT, "audio", kind, f"{ord(ch):04x}.mp3")


async def gen_one(edge_tts, connector, proxy, kind, ch, word):
    path = audio_path(kind, ch)
    if os.path.exists(path) and os.path.getsize(path) > 2000:
        return "skip"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = f"{ch}。{word}。"
    comm = edge_tts.Communicate(text, VOICES[kind], rate=RATE,
                                connector=connector, proxy=proxy)
    tmp = path + ".tmp"
    await comm.save(tmp)
    # 有 ffmpeg 就壓到 32kbps 單聲道（語音夠清晰，倉庫唔好太大）
    import shutil, subprocess
    if shutil.which("ffmpeg"):
        small = path + ".small.mp3"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp,
                            "-ac", "1", "-ar", "24000", "-b:a", "32k", small],
                           capture_output=True)
        if r.returncode == 0 and os.path.getsize(small) > 1500:
            os.replace(small, tmp)
        elif os.path.exists(small):
            os.remove(small)
    size = os.path.getsize(tmp)
    if size <= 2000:
        os.remove(tmp)
        raise RuntimeError(f"{ch} {kind} 音檔太細（{size} bytes），疑似生成失敗")
    os.replace(tmp, path)
    return f"{size}B"


async def main_async(chars):
    try:
        import edge_tts
    except ImportError:
        print("FAIL: 未安裝 edge-tts（pip install edge-tts）", file=sys.stderr)
        return 1
    proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or None
    connector = None
    cafile = os.environ.get("SSL_CERT_FILE")
    if cafile and os.path.exists(cafile):
        # edge-tts 寫死 certifi SSL_CTX，本地經代理時要換系統 CA 先驗到證書
        import edge_tts.communicate as _comm
        _comm.SSL_CTX = ssl.create_default_context(cafile=cafile)
    if proxy:
        import aiohttp
        ctx = ssl.create_default_context(cafile=cafile) if cafile and os.path.exists(cafile) \
            else ssl.create_default_context()
        connector = aiohttp.TCPConnector(ssl=ctx)
    sem = asyncio.Semaphore(6)
    done = skipped = 0
    failures = []

    async def task(kind, c):
        nonlocal done, skipped
        async with sem:
            for attempt in range(3):
                try:
                    r = await gen_one(edge_tts, connector, proxy, kind, c["ch"], c["word"])
                    if r == "skip":
                        skipped += 1
                    else:
                        done += 1
                    return
                except Exception as e:  # noqa: BLE001
                    if attempt == 2:
                        failures.append(f"{c['ch']} {kind}: {e}")
                    else:
                        await asyncio.sleep(2 * (attempt + 1))

    await asyncio.gather(*(task(kind, c) for c in chars for kind in VOICES))
    print(f"audio: generated {done}, skipped(existing) {skipped}, failed {len(failures)}")
    for f in failures[:20]:
        print("FAIL", f, file=sys.stderr)
    return 1 if failures else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chars", default="", help="只生成呢啲字（預設全部 index 字）")
    args = ap.parse_args()
    index = json.load(open(f"{ROOT}/data/index.json", encoding="utf-8"))
    chars = index["chars"]
    if args.chars:
        want = set(args.chars)
        chars = [c for c in chars if c["ch"] in want]
        missing = want - {c["ch"] for c in chars}
        if missing:
            print(f"FAIL: index 冇呢啲字 {''.join(sorted(missing))}", file=sys.stderr)
            return 1
    return asyncio.run(main_async(chars))


if __name__ == "__main__":
    sys.exit(main())
