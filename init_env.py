#!/usr/bin/env python3
"""Создает локальные секреты. Существующий .env не изменяет."""
import os,secrets
from pathlib import Path
p=Path(__file__).with_name('.env')
with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf8') as out:
    for key in ('POSTGRES_PASSWORD','WARRANTY_API_TOKEN','N8N_ENCRYPTION_KEY'):out.write(key+'='+secrets.token_hex(32)+'\n')
    out.write('TELEGRAM_BOT_TOKEN=\nTELEGRAM_CHAT_ID=\nAUDIT_TIMEZONE=Europe/Moscow\n')
print('.env создан. Не добавляйте его в Git/архив.')
