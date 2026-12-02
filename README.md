# eva-feed

XML-фід для маркетплейсу EVA.UA, зібраний з YML-вивантаження SalesDrive.

**Посилання для кабінету EVA:** https://uztechnologyua-maker.github.io/eva-feed/eva.xml

Оновлюється щогодини (GitHub Actions, о :07 UTC). Звіт останньої збірки: `report.json` поруч із фідом.

Що робить конвертер (`yml2eva.py`, вимоги EVA: https://sellersupport.eva.ua/article/pidhotovka-prays-listu-xml):
- `oldprice` → `price_old` (перекреслена ціна), `quantity_in_stock` → `stock_quantity`, `available` за залишком;
- товари з ціною 0 не потрапляють у фід;
- описи в CDATA, без керівних символів;
- характеристики довші за 255 символів не передаються (повний текст лишається в описі), порожні — відкидаються;
- додається «Країна виробництва» з «Країна-виробник»;
- фото: биті посилання виправляються або відкидаються, неквадратні чи менші за 512×512 доповнюються білими полями до квадрата (`squareimg.py`) і публікуються тут же, в `/img/`.

Посилання SalesDrive вписане у `.github/workflows/feed.yml` (секрет `SALESDRIVE_YML_URL`, якщо його додати, має пріоритет).
Запустити вручну: Actions → EVA feed → Run workflow.
