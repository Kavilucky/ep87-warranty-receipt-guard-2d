#!/usr/bin/env python3
"""Локальный HTTP API и плановый опрос Telegram через n8n."""
from http.server import BaseHTTPRequestHandler,HTTPServer
import base64,hmac,json,os,sys
from store import connect,upload,confirm,history,document,remind
from bot import Telegram,dispatch

MAX_BODY=6*1024*1024


def poll(conn,client,chat):
    if not conn.execute('SELECT pg_try_advisory_lock(8711) AS locked').fetchone()['locked']:return {'status':'busy'}
    try:
        offset=conn.execute('SELECT next_offset FROM telegram_cursor WHERE id=1').fetchone()['next_offset']
        updates=client.call('getUpdates',{'offset':offset,'limit':2,'timeout':0,'allowed_updates':['message']})
        api={'upload':lambda rid,kind,photo,parent=None:upload(conn,rid,kind,photo,parent),'confirm':lambda rid,body:confirm(conn,rid,body),'history':lambda rid:history(conn,rid),'document':lambda docid:document(conn,docid)}
        counts={}
        for event in updates:
            state=dispatch(event,chat,client,api);counts[state]=counts.get(state,0)+1
            conn.execute('UPDATE telegram_cursor SET next_offset=GREATEST(next_offset,%s) WHERE id=1',(event['update_id']+1,))
        def send(rec,message):client.call('sendMessage',{'chat_id':chat,'text':f'{rec["name"]} • S/N {rec["serial"]}\n{message}'})
        return {'status':'ok','updates':counts,'reminders':remind(conn,send)}
    finally:conn.execute('SELECT pg_advisory_unlock(8711)')


def tick():
    token=os.getenv('TELEGRAM_BOT_TOKEN','');chat=os.getenv('TELEGRAM_CHAT_ID','')
    if not token or not chat:return {'status':'telegram_disabled'}
    with connect() as conn:return poll(conn,Telegram(token),chat)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode('utf8');self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)

    def do_POST(self):
        token=os.getenv('WARRANTY_API_TOKEN','')
        if not token or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):return self.reply(401,{'error':'unauthorized'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<=size<=MAX_BODY:return self.reply(413,{'error':'body too large'})
            body=json.loads(self.rfile.read(size) or b'{}')
            if not isinstance(body,dict):raise ValueError('Нужен JSON-объект.')
            if self.path=='/tick':return self.reply(200,tick())
            with connect() as conn:
                if self.path=='/upload':
                    photo=base64.b64decode(body.get('photo_b64',''),validate=True)
                    result=upload(conn,body.get('id'),body.get('kind'),photo,body.get('parent_id'),body.get('quad'))
                elif self.path=='/confirm':result=confirm(conn,body.get('id'),body)
                elif self.path=='/history':result=history(conn,body.get('id'))
                elif self.path=='/document':
                    row=document(conn,body.get('document_id'));result={k:row[k] for k in ('document_id','device_id','kind','sha256')};result['photo_b64']=base64.b64encode(row['photo']).decode('ascii')
                else:return self.reply(404,{'error':'not found'})
            return self.reply(200,result)
        except (ValueError,TypeError,KeyError) as exc:
            return self.reply(400,{'error':str(exc)[:250]})
        except Exception as exc:
            # Не выводим токены, фото и содержание документов в журнал.
            print('Ошибка сервиса:',type(exc).__name__,file=sys.stderr)
            return self.reply(502,{'error':'Операция не завершена. Проверьте журнал и повторите.'})


if __name__=='__main__':
    if not os.getenv('WARRANTY_API_TOKEN'):raise SystemExit('WARRANTY_API_TOKEN отсутствует.')
    HTTPServer(('0.0.0.0',8080),Handler).serve_forever()
