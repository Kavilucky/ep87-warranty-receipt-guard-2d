# Ловец гарантии — чек выцвел, а техника сломалась

Учебный шаблон канала [@ByteAutomate_AI](https://t.me/ByteAutomate_AI). На своем VPS без подписки на сервис OCR: Docker Compose, PostgreSQL, Python, OpenCV adaptiveThreshold, Tesseract OCR, n8n и Telegram. Оригиналы фото, подтверждение даты покупки/срока, уведомление за 14 дней и неизменяемая история замен `parent_id`.

```bash
git clone https://github.com/Kavilucky/ep87-warranty-receipt-guard-2d
cd ep87-warranty-receipt-guard-2d
python3 init_env.py
docker compose up -d --build
```

Настройка, учебный сценарий и команды бота в [QUICKSTART.md](QUICKSTART.md). 45 офлайн-тестов (`python -m unittest -v test_core.py`), валидатор n8n 0/0. Работа реальных Docker, OCR, PostgreSQL и Telegram на VPS предстоит проверке. OCR предлагает кандидаты, даты и условия сверяет человек, полностью исчезнувший текст требует другого документа. Сценарные потери 8 000–25 000 ₽ — оценка, пример.

Секреты в локальном `.env`, личные документы закрыты. Резервные копии по правилу 3-2-1. Cloudflare Tunnel для защищенной веб-админки необязателен.

Вопросы и внедрение под ключ: @konstantin_100.
VPS: https://timeweb.cloud/r/nf413716 (партнёрская ссылка: автор получает вознаграждение; условия проверяйте при заказе).

Лицензия MIT.
