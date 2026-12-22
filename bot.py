#!/usr/bin/env python3
"""Telegram: только разрешенный личный чат, сохранение исходных байтов документов."""
import json,secrets,urllib.request,urllib.parse,urllib.error
from core import ident
from ocr import MAX_IMAGE

HELP=('Прикрепите фото как файл (JPG/PNG). Подпись /receipt ID — чек, /serial ID — наклейка S/N. '
      '/replacement NEW_ID PARENT_ID — документ замены, затем /serial NEW_ID. /repair ID — документ ремонта. '
      'Подтвердите по документам: /confirm ID | название | S/N | YYYY-MM-DD покупки | YYYY-MM-DD окончания | YYYY-MM-DD замены (последнее поле только для замены). '
      '/history ID — цепочка и номера документов; /doc НОМЕР — получить исходное фото.')


class Telegram:
    def __init__(self,token):
        self.base='https://api.telegram.org/bot'+token+'/'
        self.files='https://api.telegram.org/file/bot'+token+'/'

    def call(self,method,data):
        req=urllib.request.Request(self.base+method,data=json.dumps(data).encode('utf8'),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=20) as response:result=json.load(response)
        except (urllib.error.URLError,TimeoutError,ValueError):raise RuntimeError('Telegram API временно недоступен.') from None
        if not result.get('ok'):raise RuntimeError('Telegram API отклонил запрос.')
        return result['result']

    def download(self,file_id):
        info=self.call('getFile',{'file_id':file_id});path=info.get('file_path','')
        if info.get('file_size',0)>MAX_IMAGE or not path or path.startswith('/') or '..' in path.split('/'):raise ValueError('Файл слишком велик или некорректен.')
        try:
            with urllib.request.urlopen(self.files+urllib.parse.quote(path,safe='/'),timeout=20) as response:data=response.read(MAX_IMAGE+1)
        except (urllib.error.URLError,TimeoutError):raise RuntimeError('Не удалось скачать документ.') from None
        if len(data)>MAX_IMAGE:raise ValueError('Фото больше 4 МБ.')
        return data

    def send_original(self,chat,row):
        data=bytes(row['photo']);boundary='audit-'+secrets.token_hex(12);extension='png' if data.startswith(b'\x89PNG') else 'jpg' if data.startswith(b'\xff\xd8') else 'bin';name=f'doc-{row["document_id"]}.{extension}'
        def part(field,value):return f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode('utf8')
        body=part('chat_id',chat)+part('caption',f'Документ {row["document_id"]} • SHA256 {row["sha256"]}')+f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+data+f'\r\n--{boundary}--\r\n'.encode()
        req=urllib.request.Request(self.base+'sendDocument',data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
        try:
            with urllib.request.urlopen(req,timeout=30) as response:result=json.load(response)
        except (urllib.error.URLError,TimeoutError,ValueError):raise RuntimeError('Не удалось отправить документ.') from None
        if not result.get('ok'):raise RuntimeError('Telegram API не принял документ.')


def upload_command(caption):
    words=caption.strip().split()
    if len(words)==3 and words[0]=='/replacement':return ident(words[1]),'replacement',ident(words[2])
    if len(words)==2 and words[0] in ('/receipt','/serial','/repair'):return ident(words[1]),words[0][1:],None
    raise ValueError('Нужна подпись к фото: /receipt ID, /serial ID, /repair ID или /replacement NEW_ID PARENT_ID.')


def confirm_command(text):
    parts=[v.strip() for v in text.split('|')];words=parts[0].split()
    if len(words)!=2 or words[0]!='/confirm' or len(parts) not in (5,6):raise ValueError('Формат /confirm указан в справке.')
    data={'name':parts[1],'serial':parts[2],'purchase_date':parts[3],'warranty_end':parts[4],'verified':True}
    if len(parts)==6:data['replacement_date']=parts[5]
    return ident(words[1]),data


def dispatch(update,allowed,client,api):
    msg=update.get('message') or {};chat=msg.get('chat') or {}
    if chat.get('type')!='private' or str(chat.get('id'))!=str(allowed):return 'ignored'
    cid=chat['id'];send=lambda value:client.call('sendMessage',{'chat_id':cid,'text':value})
    try:
        if msg.get('photo') or msg.get('document'):
            rid,kind,parent=upload_command(msg.get('caption',''));item=msg.get('document') or max(msg['photo'],key=lambda x:x['width']*x['height'])
            r=api['upload'](rid,kind,client.download(item['file_id']),parent);ocr=r['ocr'];send(f'ID {rid}; документ №{r["document_id"]} сохранен.\nДаты-кандидаты: {", ".join(ocr["dates"]) or "нет"}.\nS/N-кандидаты: {", ".join(ocr["serial_candidates"]) or "нет"}.\n'+ocr['note']+'\n'+HELP);return 'document'
        text=(msg.get('text') or '').strip()
        if text.startswith('/confirm '):
            rid,data=confirm_command(text);r=api['confirm'](rid,data);send(f'Подтверждено: {r["id"]}, {r["name"]}, S/N {r["serial"]}, до {r["warranty_end"]}.');return 'confirmed'
        if text.startswith('/history '):
            words=text.split()
            if len(words)!=2:raise ValueError('Формат /history ID.')
            records=api['history'](ident(words[1]))['records'];lines=[]
            for r in records:
                lines.append(f'{r["id"]} • {r["state"]} • родитель {r["parent_id"] or "—"}\n{r["name"] or "ожидает сверки"} • S/N {r["serial"] or "—"} • до {r["warranty_end"] or "—"}\nДокументы: '+(', '.join(f'{x["kind"]} #{x["document_id"]}' for x in r['documents']) or '—'))
            # Telegram ограничивает длину сообщения. Длинная история разбивается на отдельные карточки.
            for line in lines:
                for at in range(0,len(line),3500):send(line[at:at+3500])
            return 'history'
        if text.startswith('/doc '):
            words=text.split()
            if len(words)!=2:raise ValueError('Формат /doc НОМЕР.')
            client.send_original(cid,api['document'](int(words[1])));return 'download'
        send(HELP);return 'help'
    except (ValueError,TypeError,KeyError) as exc:
        send('НУЖНО УТОЧНИТЬ. '+str(exc)[:250]+'\n'+HELP);return 'invalid'
