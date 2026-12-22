#!/usr/bin/env python3
"""Хранилище PostgreSQL: исходники, подтверждение, неизменяемая родительская цепочка."""
import hashlib
from datetime import date,timedelta
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from core import ident,KINDS,confirmed_fields,required_docs,notice
from ocr import recognize


def connect():
    return psycopg.connect(autocommit=True,row_factory=dict_row,connect_timeout=5)


def lock(conn):
    # Одна домашняя база: согласуем изменения цепочек и уведомления в транзакции.
    conn.execute('SELECT pg_advisory_xact_lock(8701)')


def get(conn,rid):
    row=conn.execute('SELECT * FROM devices WHERE id=%s',(ident(rid),)).fetchone()
    if not row:raise ValueError('Запись не найдена. Сначала загрузите документ.')
    return row


def public(row):
    keys=('id','parent_id','state','name','serial','purchase_date','warranty_end','replacement_date')
    return {k:row[k].isoformat() if isinstance(row[k],date) else row[k] for k in keys}


def upload(conn,rid,kind,photo,parent_id=None,quad=None):
    rid=ident(rid)
    if kind not in KINDS:raise ValueError('Неизвестный тип документа.')
    parent_id=ident(parent_id) if parent_id is not None else None
    if kind=='replacement' and not parent_id:raise ValueError('Для документа замены нужен ID родителя.')
    if parent_id and (kind!='replacement' or parent_id==rid):raise ValueError('Родитель указывается только при замене.')
    digest=hashlib.sha256(photo).hexdigest();ocr=recognize(photo,quad)
    with conn.transaction():
        lock(conn)
        old=conn.execute('SELECT * FROM devices WHERE id=%s',(rid,)).fetchone()
        if kind=='repair':
            if not old or old['state']=='pending':raise ValueError('Для ремонта выберите подтвержденное устройство.')
        else:
            if parent_id:
                parent=get(conn,parent_id)
                # Уже подтвержденную связь нельзя менять. Повтор документа замены идемпотентен.
                if parent['state']!='active' and not (old and old['parent_id']==parent_id and old['state']!='pending'):
                    raise ValueError('Родитель уже заменен или еще не подтвержден.')
            if not old:
                conn.execute('INSERT INTO devices(id,parent_id) VALUES(%s,%s)',(rid,parent_id))
            elif parent_id and old['parent_id']!=parent_id:
                # Можно начать с фото серийника, затем связать еще не подтвержденную запись.
                has_receipt=conn.execute("SELECT 1 FROM documents WHERE device_id=%s AND kind='receipt'",(rid,)).fetchone()
                if old['state']!='pending' or old['parent_id'] is not None or has_receipt:raise ValueError('Нельзя менять родителя существующей записи.')
                conn.execute('UPDATE devices SET parent_id=%s WHERE id=%s',(parent_id,rid))
            if kind=='receipt' and get(conn,rid)['parent_id'] is not None:raise ValueError('Чек исходной покупки уже в истории родителя; для новой карточки нужен документ замены.')
        rec=get(conn,rid)
        existing=conn.execute('SELECT document_id,ocr FROM documents WHERE device_id=%s AND kind=%s AND sha256=%s',(rid,kind,digest)).fetchone()
        if existing:return {**public(rec),'document_id':existing['document_id'],'ocr':existing['ocr'],'duplicate':True}
        row=conn.execute('INSERT INTO documents(device_id,kind,photo,sha256,ocr) VALUES(%s,%s,%s,%s,%s) RETURNING document_id',(rid,kind,photo,digest,Jsonb(ocr))).fetchone()
        return {**public(rec),'document_id':row['document_id'],'ocr':ocr,'duplicate':False}


def confirm(conn,rid,body):
    rid=ident(rid)
    with conn.transaction():
        lock(conn);rec=get(conn,rid);parent=get(conn,rec['parent_id']) if rec['parent_id'] else None
        fields=confirmed_fields(body,parent)
        if rec['state']!='pending':
            if all(rec[k]==v for k,v in fields.items()):return public(rec)
            raise ValueError('Подтвержденная запись неизменна. Для замены создайте дочернюю карточку; ремонт добавьте документом.')
        kinds={row['kind'] for row in conn.execute('SELECT DISTINCT kind FROM documents WHERE device_id=%s',(rid,)).fetchall()}
        missing=required_docs(parent)-kinds
        if missing:raise ValueError('Нужны документы: '+', '.join(sorted(missing)))
        if parent and parent['state']!='active':raise ValueError('Родитель уже заменен другой карточкой.')
        duplicate=conn.execute("SELECT id FROM devices WHERE state<>'pending' AND name_key=%s AND serial_key=%s",(fields['name_key'],fields['serial_key'])).fetchone()
        if duplicate:raise ValueError('Такое устройство с серийным номером уже подтверждено.')
        conn.execute('''UPDATE devices SET state='active',name=%s,name_key=%s,serial=%s,serial_key=%s,purchase_date=%s,warranty_end=%s,replacement_date=%s,confirmed_at=now() WHERE id=%s''',
                     (*[fields[k] for k in ('name','name_key','serial','serial_key','purchase_date','warranty_end','replacement_date')],rid))
        if parent:conn.execute("UPDATE devices SET state='replaced' WHERE id=%s",(parent['id'],))
        return public(get(conn,rid))


def history(conn,rid):
    rec=get(conn,rid)
    records=conn.execute('''WITH RECURSIVE ancestors AS (
        SELECT id,parent_id FROM devices WHERE id=%s UNION ALL
        SELECT d.id,d.parent_id FROM devices d JOIN ancestors a ON d.id=a.parent_id
    ), descendants AS (
        SELECT d.* FROM devices d JOIN ancestors a ON d.id=a.id WHERE a.parent_id IS NULL
        UNION ALL SELECT d.* FROM devices d JOIN descendants prev ON d.parent_id=prev.id
    ) SELECT * FROM descendants ORDER BY created_at,id''',(rec['id'],)).fetchall()
    result=[]
    for r in records:
        docs=conn.execute('SELECT document_id,kind,sha256 FROM documents WHERE device_id=%s ORDER BY document_id',(r['id'],)).fetchall()
        result.append({**public(r),'documents':docs})
    return {'records':result}


def document(conn,doc_id):
    if isinstance(doc_id,bool) or not isinstance(doc_id,int) or doc_id<1:raise ValueError('Нужен числовой номер документа.')
    row=conn.execute('SELECT document_id,device_id,kind,photo,sha256 FROM documents WHERE document_id=%s',(doc_id,)).fetchone()
    if not row:raise ValueError('Документ не найден.')
    return row


def remind(conn,send,today=None):
    today=today or date.today();sent=0
    candidates=conn.execute("SELECT id FROM devices WHERE state='active' AND warranty_end BETWEEN %s AND %s ORDER BY warranty_end,id",(today,today+timedelta(days=14))).fetchall()
    for candidate in candidates:
        with conn.transaction():
            lock(conn);r=get(conn,candidate['id']);message=notice(r['warranty_end'],today) if r['state']=='active' else None
            if not message:continue
            if conn.execute('SELECT 1 FROM reminders WHERE device_id=%s AND warranty_end=%s',(r['id'],r['warranty_end'])).fetchone():continue
            send(public(r),message);conn.execute('INSERT INTO reminders(device_id,warranty_end) VALUES(%s,%s)',(r['id'],r['warranty_end']));sent+=1
    return sent
