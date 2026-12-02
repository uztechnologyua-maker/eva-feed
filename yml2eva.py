#!/usr/bin/env python3
"""Конвертер YML-вивантаження SalesDrive у XML-фід для EVA.UA.

Вимоги EVA: https://sellersupport.eva.ua/article/pidhotovka-prays-listu-xml
Використання:
    python3 yml2eva.py <url-або-файл YML> <вихідний eva.xml> [звіт.json]
Лише стандартна бібліотека Python 3.
"""
import datetime
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAX_PICS = 15
MAX_PARAM = 255
MAX_NAME = 255
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def load(src):
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=120).read()
    with open(src, "rb") as f:
        return f.read()


def clean(s):
    return CTRL.sub("", (s or "")).strip()


def cdata(s):
    return "<![CDATA[" + clean(s).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def fix_pic(u):
    u = clean(u)
    u = re.sub(r"^https:/(?!/)", "https://", u)
    # посилання www.dropbox.com віддає сторінку перегляду — беремо прямий хост
    u = re.sub(r"^https://www\.dropbox\.com/", "https://dl.dropboxusercontent.com/", u)
    u = u.replace(" ", "%20")
    return u


def num(s):
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def fmt(x):
    return ("%.2f" % x).rstrip("0").rstrip(".")


def convert(raw, pic_map=None):
    root = ET.fromstring(raw)
    shop = root.find("shop")
    report = {"skipped_price0": [], "param_dropped_too_long": [], "dup_name": [],
              "brand_not_in_name": [], "params_lt2": [], "desc_lt30": [],
              "no_picture": [], "pics_cut": [], "pic_url_fixed": [],
              "oldprice_dropped": [], "name_too_long": []}
    offers = shop.find("offers").findall("offer")
    names = {}
    for o in offers:
        names.setdefault(clean(o.findtext("name_ua")).lower(), []).append(o.get("id"))

    out = []
    w = out.append
    w('<?xml version="1.0" encoding="UTF-8"?>\n')
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=2)))
    w('<yml_catalog date="%s">\n<shop>\n' % now.strftime("%Y-%m-%d %H:%M"))
    for tag in ("name", "company", "url"):
        v = clean(shop.findtext(tag))
        if v:
            w("<%s>%s</%s>\n" % (tag, escape(v[:255]), tag))
    w("<currencies>\n")
    for c in shop.find("currencies"):
        w('<currency id=%s rate=%s/>\n' % (quoteattr(c.get("id")), quoteattr(c.get("rate"))))
    w("</currencies>\n<categories>\n")
    for c in shop.find("categories"):
        attrs = "id=" + quoteattr(c.get("id"))
        if c.get("parentId"):
            attrs += " parentId=" + quoteattr(c.get("parentId"))
        if c.get("eva_id"):
            attrs += " eva_id=" + quoteattr(c.get("eva_id"))
        w("<category %s>%s</category>\n" % (attrs, escape(clean(c.text)[:255])))
    w("</categories>\n<offers>\n")

    n_out = 0
    for o in offers:
        oid = o.get("id")
        price = num(o.findtext("price"))
        if price <= 0:
            report["skipped_price0"].append(oid)
            continue
        qty = int(num(o.findtext("quantity_in_stock") or o.findtext("stock_quantity")))
        qty = max(qty, 0)
        old = num(o.findtext("oldprice") or o.findtext("price_old") or o.findtext("old_price"))
        name_ua = clean(o.findtext("name_ua"))
        name_ru = clean(o.findtext("name"))
        vendor = clean(o.findtext("vendor"))
        if len(names.get(name_ua.lower(), [])) > 1:
            report["dup_name"].append(oid)
        if vendor and vendor.lower() not in name_ua.lower():
            report["brand_not_in_name"].append(oid)
        if len(name_ua) > MAX_NAME:
            report["name_too_long"].append(oid)

        w("<offer id=%s available=%s>\n" % (quoteattr(oid), quoteattr("true" if qty > 0 else "false")))
        w("<price>%s</price>\n" % fmt(price))
        if old > price:
            w("<price_old>%s</price_old>\n" % fmt(old))
        elif old:
            report["oldprice_dropped"].append(oid)
        w("<stock_quantity>%d</stock_quantity>\n" % qty)
        w("<currencyId>%s</currencyId>\n" % escape(clean(o.findtext("currencyId")) or "UAH"))
        w("<categoryId>%s</categoryId>\n" % escape(clean(o.findtext("categoryId"))))
        url = clean(o.findtext("url"))
        if url:
            w("<url>%s</url>\n" % escape(url[:500]))
        pics, seen = [], set()
        for p in o.findall("picture"):
            u0 = clean(p.text)
            u = fix_pic(u0)
            if u and u not in seen:
                seen.add(u)
                pics.append(u)
                if u != u0:
                    report["pic_url_fixed"].append(oid)
        if pic_map:
            pics = [m for m in (pic_map(u) for u in pics) if m]
        if len(pics) > MAX_PICS:
            report["pics_cut"].append(oid)
            pics = pics[:MAX_PICS]
        if not pics:
            report["no_picture"].append(oid)
        for u in pics:
            w("<picture>%s</picture>\n" % escape(u))
        w("<vendor>%s</vendor>\n" % escape(vendor))
        art = clean(o.findtext("article") or o.findtext("vendorCode"))
        if art:
            w("<article>%s</article>\n" % escape(art))
        if name_ru:
            w("<name>%s</name>\n" % escape(name_ru[:MAX_NAME]))
        w("<name_ua>%s</name_ua>\n" % escape(name_ua[:MAX_NAME]))
        d_ru = o.findtext("description")
        d_ua = o.findtext("description_ua") or d_ru
        if d_ru and clean(d_ru):
            w("<description>%s</description>\n" % cdata(d_ru))
        w("<description_ua>%s</description_ua>\n" % cdata(d_ua))
        if len(re.sub(r"<[^>]+>|\s+", " ", d_ua or "").strip()) < 30:
            report["desc_lt30"].append(oid)

        params, pnames = [], set()
        for p in o.findall("param"):
            pn = clean(p.get("name"))
            pv = clean("".join(p.itertext()))
            if not pn or not pv:
                continue
            if len(pv) > MAX_PARAM:
                # обрізаний перелік (напр. комплектація) вводив би покупця в оману —
                # параметр не передаємо, повний текст лишається в описі
                report["param_dropped_too_long"].append("%s: %s (%d симв.)" % (oid, pn, len(pv)))
                continue
            params.append((pn, pv))
            pnames.add(pn.lower())
        country = next((v for n, v in params if n.lower() == "країна-виробник"), None)
        if country and "країна виробництва" not in pnames:
            params.append(("Країна виробництва", country))
        if len(params) < 2:
            report["params_lt2"].append(oid)
        for pn, pv in params:
            w("<param name=%s>%s</param>\n" % (quoteattr(pn), escape(pv)))
        w("</offer>\n")
        n_out += 1

    w("</offers>\n</shop>\n</yml_catalog>\n")
    report["offers_in"] = len(offers)
    report["offers_out"] = n_out
    return "".join(out), report


def main():
    src, dst = sys.argv[1], sys.argv[2]
    pic_map = None
    img_dir = os.environ.get("EVA_IMG_DIR")
    if img_dir:
        import squareimg
        fixer = squareimg.Fixer(img_dir, os.environ["EVA_IMG_BASE"],
                                os.environ.get("EVA_IMG_CACHE", os.path.join(img_dir, "cache.json")))
        pic_map = fixer.map
    raw = load(src)
    if img_dir:
        urls = [fix_pic(p.text) for p in ET.fromstring(raw).iter("picture") if p.text]
        fixer.prefetch(urls)
    xml, report = convert(raw, pic_map)
    if img_dir:
        fixer.save()
        report["images"] = fixer.stats
    ET.fromstring(xml.encode("utf-8"))  # перевірка, що XML коректний
    with open(dst, "w", encoding="utf-8") as f:
        f.write(xml)
    if len(sys.argv) > 3:
        with open(sys.argv[3], "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print("offers %d -> %d" % (report["offers_in"], report["offers_out"]))
    for k, v in report.items():
        if isinstance(v, dict):
            print("  %s: %s" % (k, v))
        elif isinstance(v, list) and v:
            print("  %s: %d" % (k, len(v)))


if __name__ == "__main__":
    main()
