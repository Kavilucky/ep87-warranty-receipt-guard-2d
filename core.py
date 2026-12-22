#!/usr/bin/env python3
"""Подтверждение гарантийных данных, подсказки OCR и календарь."""
from datetime import date, timedelta
import re
import unicodedata

ID_RX=re.compile(r'^[A-Za-z0-9_-]{1,40}$')
DATE_RX=re.compile(r'(?<!\d)(\d{2}[./-]\d{2}[./-]\d{4}|\d{4}-\d{2}-\d{2})(?!\d)')
SN_RX=re.compile(r'(?im)(?:\bS\s*/?\s*N\b|\bSERIAL(?:\s+NO)?\b|серийн(?:ый|ого)\s+номер)\s*[:#№ -]*([A-ZА-Я0-9][A-ZА-Я0-9./_-]{2,79})')
KINDS={'receipt','serial','replacement','repair'}


def ident(value):
    if not isinstance(value,str) or not ID_RX.fullmatch(value):
        raise ValueError('ID: до 40 символов латиницы, цифр, нижнего подчеркивания или дефиса.')
    return value


def full_date(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
        raise ValueError('Дата нужна полностью в формате YYYY-MM-DD.')
    return date.fromisoformat(value)


def clean_text(value,field,limit=100):
    if not isinstance(value,str):raise ValueError(f'Заполните {field}.')
    value=' '.join(unicodedata.normalize('NFKC',value).split())
    if not 1<=len(value)<=limit or any(ord(ch)<32 for ch in value):raise ValueError(f'Проверьте {field}.')
    return value


def serial_key(value):
    # Не выбрасываем дефисы, нули, дроби и похожие буквы: это может быть другой номер.
    return clean_text(value,'серийный номер',80).casefold()


def candidates(text):
    text=text[:4000] if isinstance(text,str) else ''
    dates=[]
    for raw in DATE_RX.findall(text):
        try:
            if re.match(r'\d{4}-',raw):d=full_date(raw)
            else:
                day,month,year=map(int,re.split(r'[./-]',raw));d=date(year,month,day)
        except ValueError:continue
        if d.isoformat() not in dates:dates.append(d.isoformat())
    serials=[]
    for raw in SN_RX.findall(text):
        if raw not in serials:serials.append(raw)
    return {'dates':dates[:10],'serial_candidates':serials[:10],'raw_text':text,
            'requires_confirmation':True,'note':'Сверьте дату покупки, S/N и срок по документам. OCR дает только кандидаты.' if text.strip() else 'Текст не распознан. Нужен исходный снимок или другой документ.'}


def confirmed_fields(body,parent=None,today=None):
    today=today or date.today()
    if body.get('verified') is not True:raise ValueError('Сначала сверьте документы; требуется verified=true.')
    purchase=full_date(body.get('purchase_date'));expiry=full_date(body.get('warranty_end'))
    if purchase>today or expiry<purchase:raise ValueError('Неверная дата покупки или окончания гарантии.')
    serial=clean_text(body.get('serial'),'серийный номер',80);name=clean_text(body.get('name'),'название устройства')
    replacement=None
    if parent:
        replacement=full_date(body.get('replacement_date'))
        if purchase!=parent['purchase_date']:raise ValueError('Дата исходной покупки должна совпасть с родительской записью.')
        if not purchase<=replacement<=today or expiry<replacement:raise ValueError('Проверьте дату замены и подтвержденный срок.')
        if parent.get('replacement_date') and replacement<parent['replacement_date']:raise ValueError('Дата замены предшествует предыдущей замене.')
        if serial_key(serial)==parent['serial_key']:raise ValueError('Для замены нужен новый S/N. Для ремонта без замены приложите документ ремонта.')
    elif body.get('replacement_date') is not None:raise ValueError('Дата замены применяется только к дочерней записи.')
    return {'name':name,'name_key':name.casefold(),'serial':serial,'serial_key':serial_key(serial),'purchase_date':purchase,'warranty_end':expiry,'replacement_date':replacement}


def required_docs(parent):
    return {'serial','replacement'} if parent else {'serial','receipt'}


def notice(expiry,today):
    days=(expiry-today).days
    if days<0:return None
    if days>14:return None
    return f'Проверьте устройство до {expiry.isoformat()}. До указанного окончания гарантии {days} дн. Сверьте условия и документы.'
