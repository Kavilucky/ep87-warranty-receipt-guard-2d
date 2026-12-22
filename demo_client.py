#!/usr/bin/env python3
"""Демо с синтетическими документами без Telegram. Команды запускаются внутри warranty-api."""
import argparse,base64,json,os,urllib.request


def call(path,body):
    req=urllib.request.Request('http://127.0.0.1:8080/'+path,data=json.dumps(body).encode('utf8'),headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['WARRANTY_API_TOKEN']})
    with urllib.request.urlopen(req,timeout=45) as response:return json.load(response)


def sample(kind,serial):
    import cv2,numpy as np
    image=np.full((720,500,3),235,dtype=np.uint8)
    labels=['DEMO ONLY','PURCHASE 15.01.2026','SHOP A'] if kind=='receipt' else ['DEMO ONLY','S/N '+serial] if kind=='serial' else ['DEMO ONLY','REPLACEMENT','S/N '+serial]
    for i,label in enumerate(labels):cv2.putText(image,label,(35,115+i*105),cv2.FONT_HERSHEY_SIMPLEX,.9,(75,75,75),2,cv2.LINE_AA)
    ok,encoded=cv2.imencode('.png',image)
    if not ok:raise RuntimeError('Не удалось создать учебное фото.')
    return base64.b64encode(encoded.tobytes()).decode('ascii')


def main():
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True);up=sub.add_parser('upload');up.add_argument('id');up.add_argument('kind',choices=['receipt','serial','replacement']);up.add_argument('--parent');up.add_argument('--serial',default='DEMO-A104');con=sub.add_parser('confirm');con.add_argument('id');con.add_argument('--name',default='DEMO COFFEE');con.add_argument('--serial',required=True);con.add_argument('--purchase',required=True);con.add_argument('--until',required=True);con.add_argument('--replacement');hist=sub.add_parser('history');hist.add_argument('id');a=ap.parse_args()
    if a.cmd=='upload':
        body={'id':a.id,'kind':a.kind,'photo_b64':sample(a.kind,a.serial)}
        if a.parent:body['parent_id']=a.parent
        out=call('upload',body)
    elif a.cmd=='confirm':
        body={'id':a.id,'name':a.name,'serial':a.serial,'purchase_date':a.purchase,'warranty_end':a.until,'verified':True}
        if a.replacement:body['replacement_date']=a.replacement
        out=call('confirm',body)
    else:out=call('history',{'id':a.id})
    print(json.dumps(out,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
