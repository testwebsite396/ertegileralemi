#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Сөйлейтін ғалам — озвучка и сборка сайта.

На GitHub всё запускается само во вкладке Actions:
  1. каждая фраза из voice/phrases.json озвучивается голосами Microsoft (edge-tts):
       Ақылды Үкі — Айгүл (или Дәулет на выбор), Түлкі, Қоян, Кірпі — Айгүл,
       Аю — Дәулет;
  2. собирается сайт в папку _site:
       _site/index.html      — сайт со списком записей
       _site/audio/*.mp3     — звук, несколько файлов
  3. для работы без интернета собирается большой файл
       _offline/soileitin-galam-kazakh.html (звук внутри).

Готовые записи хранятся в voice/audio_cache и повторно не скачиваются
(на GitHub эту папку сохраняет actions/cache между запусками).

Запуск на своём компьютере:  python3 voice/make_voice.py
"""
import argparse
import asyncio
import base64
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TEMPLATE = os.path.join(ROOT, "index.html")
PHRASES = os.path.join(HERE, "phrases.json")
CACHE = os.path.join(HERE, "audio_cache")
OFFLINE_NAME = "soileitin-galam-kazakh.html"
MAX_PACK = 8 * 1024 * 1024

# голос, скорость, высота для каждого персонажа
VOICES = {
    "owl":      ("kk-KZ-AigulNeural",  "-5%", "+0Hz"),
    "owl-m":    ("kk-KZ-DauletNeural", "-5%", "+0Hz"),   # Ақылды Үкі мужским голосом
    "fox":      ("kk-KZ-AigulNeural",  "+0%", "+8Hz"),
    "rabbit":   ("kk-KZ-AigulNeural",  "+5%", "+20Hz"),
    "hedgehog": ("kk-KZ-AigulNeural",  "+0%", "+14Hz"),
    "bear":     ("kk-KZ-DauletNeural", "-8%", "-4Hz"),
}
ORDER = ["owl", "fox", "rabbit", "hedgehog", "bear", "owl-m"]   # сначала то, что слышат чаще
NAMES = {"owl": "Ақылды Үкі — Айгүл", "owl-m": "Ақылды Үкі — Дәулет", "fox": "Түлкі",
         "rabbit": "Қоян", "hedgehog": "Кірпі", "bear": "Аю"}

RETRIES = 3          # попыток на одну фразу
STREAK = 15          # столько ошибок подряд → пауза (сервис просит не спешить)
MAX_PAUSES = 5       # после стольких пауз останавливаемся до следующего запуска


def ensure_edge_tts():
    try:
        import edge_tts  # noqa: F401
        return
    except ImportError:
        pass
    print("Устанавливаю программу edge-tts...")
    cmd = [sys.executable, "-m", "pip", "install", "--user", "--upgrade", "edge-tts"]
    if subprocess.call(cmd) != 0 and subprocess.call(cmd + ["--break-system-packages"]) != 0:
        print("Не удалось установить edge-tts. Выполните:  python3 -m pip install --user edge-tts")
        sys.exit(1)
    import site
    p = site.getusersitepackages()
    if p not in sys.path:
        sys.path.append(p)


def load_items():
    with open(PHRASES, encoding="utf-8") as f:
        items = json.load(f)
    # каждую фразу совёнка озвучиваем двумя голосами — их можно переключать на сайте
    items = items + [{"key": "owl-m|" + it["text"], "voice": "owl-m", "text": it["text"]}
                     for it in items if it["voice"] == "owl"]
    return items


def cache_path(item):
    voice, rate, pitch = VOICES.get(item["voice"], VOICES["owl"])
    h = hashlib.sha1(f'{voice}|{rate}|{pitch}|{item["text"]}'.encode("utf-8")).hexdigest()[:16]
    return os.path.join(CACHE, h + ".mp3")


def ready(path):
    return os.path.exists(path) and os.path.getsize(path) > 0


class Gate:
    """Общая «дверь»: если сервис много раз подряд отказал — все ждут."""

    def __init__(self):
        self.streak, self.pauses, self.stop = 0, 0, False
        self.open = asyncio.Event()
        self.open.set()

    def ok(self):
        self.streak = 0

    async def fail(self):
        self.streak += 1
        if self.streak < STREAK or not self.open.is_set() or self.stop:
            return
        self.open.clear()
        self.pauses += 1
        if self.pauses > MAX_PAUSES:
            print("  Сервис озвучки пока не отвечает. Остальное доделает следующий запуск.")
            self.stop = True
            self.open.set()
            return
        pause = min(600, 60 * 2 ** (self.pauses - 1))
        print(f"  Сервис просит подождать — пауза {pause // 60} мин. ({self.pauses} из {MAX_PAUSES})")
        await asyncio.sleep(pause)
        self.streak = 0
        self.open.set()


async def synth(edge_tts, item, path):
    voice, rate, pitch = VOICES.get(item["voice"], VOICES["owl"])
    tmp = path + ".part"
    try:
        comm = edge_tts.Communicate(item["text"], voice, rate=rate, pitch=pitch)
        await comm.save(tmp)
        if os.path.getsize(tmp) < 200:
            raise RuntimeError("пустая запись")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


async def synth_all(jobs, parallel, minutes):
    import edge_tts
    os.makedirs(CACHE, exist_ok=True)
    gate, deadline, t0 = Gate(), time.time() + minutes * 60, time.time()
    st = {"done": 0, "failed": 0, "skipped": 0, "errors": [], "dead": {}}
    # проверяем каждый голос на самой короткой фразе
    alive = set()
    for v in ORDER:
        mine = [j for j in jobs if j[0]["voice"] == v]
        if not mine:
            continue
        item, path = min(mine, key=lambda j: len(j[0]["text"]))
        err = ""
        for attempt in range(RETRIES):
            try:
                await synth(edge_tts, item, path)
                alive.add(v)
                st["done"] += 1
                break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                await asyncio.sleep(3 * (attempt + 1))
        if v not in alive:
            st["dead"][NAMES[v]] = err
            print(f"  Голос «{NAMES[v]}» сейчас не отвечает: {err[:160]}")
    q = asyncio.Queue()
    for item, path in jobs:
        if item["voice"] in alive and not ready(path):
            q.put_nowait((item, path))
        elif item["voice"] not in alive:
            st["skipped"] += 1
    total = q.qsize()

    async def worker():
        while True:
            try:
                item, path = q.get_nowait()
            except asyncio.QueueEmpty:
                return
            if gate.stop or time.time() > deadline:
                st["skipped"] += 1
                continue
            for attempt in range(RETRIES):
                await gate.open.wait()
                if gate.stop:
                    break
                try:
                    await synth(edge_tts, item, path)
                    gate.ok()
                    st["done"] += 1
                    break
                except Exception as e:
                    await gate.fail()
                    if attempt == RETRIES - 1:
                        st["failed"] += 1
                        if len(st["errors"]) < 5:
                            st["errors"].append(f"{type(e).__name__}: {e}"[:200])
                    else:
                        await asyncio.sleep(2 * (attempt + 1))
            n = st["done"] + st["failed"]
            if n % 100 == 0:
                speed = n / max(1, time.time() - t0)
                print(f"  озвучено {st['done']}, ошибок {st['failed']}, осталось ~{q.qsize()}  ({speed:.1f} фраз/с)")

    if total:
        print(f"  Новых записей нужно: {total}. Работаем в {parallel} потока(ов)...")
        await asyncio.gather(*(worker() for _ in range(parallel)))
    if time.time() > deadline:
        print(f"  Время запуска ({minutes:.0f} мин.) закончилось — остальное доделает следующий запуск.")
    return st


def inject(html, start, end, data):
    a, b = html.index(start) + len(start), html.index(end)
    return html[:a] + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + html[b:]


def build_site(items, out_dir):
    """_site: index.html + audio/*.mp3 (записи склеены в несколько файлов, сайт берёт нужный кусок)."""
    audio_dir = os.path.join(out_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    for old in os.listdir(audio_dir):
        os.remove(os.path.join(audio_dir, old))
    groups = {"aigul": [], "daulet": [], "characters": []}
    for it in items:
        path = cache_path(it)
        if ready(path):
            g = "aigul" if it["voice"] == "owl" else "daulet" if it["voice"] == "owl-m" else "characters"
            groups[g].append((it["key"], path))
    files, index = [], {}
    for g, lst in groups.items():
        out, size, part = None, 0, 0
        for key, path in lst:
            with open(path, "rb") as f:
                data = f.read()
            if out is None or size + len(data) > MAX_PACK:
                if out:
                    out.close()
                part += 1
                name = f"audio/{g}-{part}.mp3"
                files.append(name)
                out, size = open(os.path.join(out_dir, name), "wb"), 0
            index[key] = [len(files) - 1, size, len(data)]
            out.write(data)
            size += len(data)
        if out:
            out.close()
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    html = inject(html, "/*PACKS-START*/", "/*PACKS-END*/", {"f": files, "i": index})
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    return sum(os.path.getsize(os.path.join(out_dir, x)) for x in files)


def build_offline(items, out_dir):
    audio = {}
    for it in items:
        path = cache_path(it)
        if ready(path):
            with open(path, "rb") as f:
                audio[it["key"]] = "data:audio/mpeg;base64," + base64.b64encode(f.read()).decode("ascii")
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    html = inject(html, "/*AUDIO-START*/", "/*AUDIO-END*/", audio)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, OFFLINE_NAME), "w", encoding="utf-8") as f:
        f.write(html)


def summary(items, size, st):
    lines = ["## Озвучка «Сөйлейтін ғалам»", "", "| Голос | Готово |", "|---|---|"]
    missing = 0
    for v in ORDER:
        mine = [it for it in items if it["voice"] == v]
        if not mine:
            continue
        ok = sum(1 for it in mine if ready(cache_path(it)))
        missing += len(mine) - ok
        mark = "✅" if ok == len(mine) else ("🟡" if ok else "❌")
        lines.append(f"| {NAMES[v]} | {mark} {ok} из {len(mine)} |")
    lines += ["", f"Звук на сайте: {size / 1024 / 1024:.1f} МБ."]
    if missing:
        lines += ["", f"⚠️ Не готово записей: {missing}. Сайт уже работает (эти фразы читает голос браузера).",
                  "Запустите **Run workflow** ещё раз — готовые записи сохранены, докачаются только недостающие."]
        if st and st["errors"]:
            lines += ["", "Пример ошибки: `" + st["errors"][0].replace("`", "'") + "`"]
    else:
        lines += ["", "🎉 Все фразы озвучены."]
    text = "\n".join(lines)
    print("\n" + text)
    sm = os.environ.get("GITHUB_STEP_SUMMARY")
    if sm:
        with open(sm, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main():
    ap = argparse.ArgumentParser(description="Озвучка и сборка сайта «Сөйлейтін ғалам»")
    ap.add_argument("--out", default=os.path.join(ROOT, "_site"))
    ap.add_argument("--offline", default=os.path.join(ROOT, "_offline"))
    ap.add_argument("--parallel", type=int, default=int(os.environ.get("VOICE_PARALLEL", 4)))
    ap.add_argument("--minutes", type=float, default=float(os.environ.get("VOICE_MINUTES", 100)))
    ap.add_argument("--no-voice", action="store_true", help="только собрать сайт из готовых записей")
    args = ap.parse_args()
    for p in (TEMPLATE, PHRASES):
        if not os.path.exists(p):
            print("Не найден файл:", os.path.relpath(p, ROOT))
            sys.exit(1)
    items = load_items()
    print(f"Записей нужно: {len(items)} (фраз {len(items) - sum(1 for i in items if i['voice'] == 'owl-m')}, Ақылды Үкі — двумя голосами).")
    st = None
    if not args.no_voice:
        jobs = sorted(((it, cache_path(it)) for it in items), key=lambda j: ORDER.index(j[0]["voice"]) if j[0]["voice"] in ORDER else 0)
        jobs = [j for j in jobs if not ready(j[1])]
        if jobs:
            ensure_edge_tts()
            st = asyncio.run(synth_all(jobs, max(1, args.parallel), args.minutes))
        else:
            print("Все записи уже готовы (из сохранённого кэша).")
    size = build_site(items, args.out)
    build_offline(items, args.offline)
    summary(items, size, st)


if __name__ == "__main__":
    main()
