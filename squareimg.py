"""Доводить фото товарів до вимог EVA: квадрат, не менше 512x512.

Фото, що вже відповідають вимогам, лишаються за оригінальним посиланням.
Решта завантажуються, доповнюються білими полями до квадрата (без обрізання),
за потреби збільшуються до 512x512, зберігаються як JPEG у EVA_IMG_DIR
і публікуються за адресою EVA_IMG_BASE/<хеш>.jpg.
Результат перевірки кешується, щоб не завантажувати всі фото щогодини.
"""
import concurrent.futures as cf
import hashlib
import io
import json
import os
import urllib.request

from PIL import Image

MIN_SIDE = 512
MAX_SIDE = 2000
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


class Fixer:
    def __init__(self, img_dir, base_url, cache_path):
        self.dir = img_dir
        self.base = base_url.rstrip("/")
        self.cache_path = cache_path
        os.makedirs(img_dir, exist_ok=True)
        try:
            with open(cache_path, encoding="utf-8") as f:
                self.cache = json.load(f)
        except (OSError, ValueError):
            self.cache = {}
        self.stats = {"ok": 0, "fixed": 0, "broken": 0, "downloaded": 0}
        self.used = set()

    @staticmethod
    def _name(url):
        return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20] + ".jpg"

    def _process(self, url):
        name = self._name(url)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            data = urllib.request.urlopen(req, timeout=60).read()
            im = Image.open(io.BytesIO(data))
            w, h = im.size
            if w == h and w >= MIN_SIDE:
                return url, {"s": "ok"}
            im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
            side = max(w, h)
            canvas = Image.new("RGB", (side, side), (255, 255, 255))
            if im.mode == "RGBA":
                canvas.paste(im, ((side - w) // 2, (side - h) // 2), im)
            else:
                canvas.paste(im, ((side - w) // 2, (side - h) // 2))
            target = min(max(side, MIN_SIDE), MAX_SIDE)
            if target != side:
                canvas = canvas.resize((target, target), Image.LANCZOS)
            canvas.save(os.path.join(self.dir, name), "JPEG", quality=88, optimize=True)
            return url, {"s": "fixed", "f": name}
        except Exception as e:  # noqa: BLE001
            return url, {"s": "broken", "e": str(e)[:120]}

    def prefetch(self, urls):
        todo = []
        for u in dict.fromkeys(urls):
            c = self.cache.get(u)
            if c is None or c["s"] == "broken" or (
                    c["s"] == "fixed" and not os.path.exists(os.path.join(self.dir, c["f"]))):
                todo.append(u)
        with cf.ThreadPoolExecutor(16) as ex:
            for u, res in ex.map(self._process, todo):
                self.cache[u] = res
                self.stats["downloaded"] += 1

    def map(self, url):
        c = self.cache.get(url)
        if c is None:
            u, c = self._process(url)
            self.cache[url] = c
            self.stats["downloaded"] += 1
        self.stats[c["s"]] += 1
        if c["s"] == "ok":
            return url
        if c["s"] == "fixed":
            self.used.add(c["f"])
            return self.base + "/" + c["f"]
        return None  # битe посилання не передаємо

    def save(self):
        # прибираємо файли, які більше не використовуються
        for fn in os.listdir(self.dir):
            if fn.endswith(".jpg") and fn not in self.used:
                os.remove(os.path.join(self.dir, fn))
        self.cache = {u: c for u, c in self.cache.items()
                      if c["s"] != "fixed" or c["f"] in self.used}
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False)
