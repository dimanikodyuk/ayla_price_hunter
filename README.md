# Ayla Price Hunter 3.0 — pre-final candidate

Windows / Raspberry Pi: Python 3.10+, `pip install -r requirements.txt`, `python app.py`, http://127.0.0.1:8096.
Stop old process, back up old directory and database (including WAL if present), extract into a fresh directory, copy only .env and prices.sqlite3 from the stopped old installation. Do not overwrite the backup. Existing table names are retained for compatibility.

All nine navigation pages use base.html. Historical signals require three prior observations older than one hour; Hotline range hints are separate and not verified deals. Telegram remains disabled. Market search is local, not active external search. Unknown availability is diagnostic only. XML feeds remain archival. Localization is dictionary-based. Seller identity on marketplaces is not fully resolved. No live-store or Flask integration verification in build environment; run `python -m unittest discover -s tests` locally before production use. This is a release candidate, not a certified production release.


4. Основні команди керування
Дія	Команда
Запуск	sudo systemctl start ayla-price-hunter
Зупинка	sudo systemctl stop ayla-price-hunter
Перезапуск	sudo systemctl restart ayla-price-hunter
Статус	systemctl status ayla-price-hunter
Логи наживо	journalctl -u ayla-price-hunter -f
Останні 100 логів	journalctl -u ayla-price-hunter -n 100
Вимкнути автозапуск	sudo systemctl disable ayla-price-hunter