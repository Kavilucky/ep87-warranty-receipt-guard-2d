#!/usr/bin/env python3
"""OpenCV: контур, выравнивание, adaptiveThreshold. Tesseract: кандидаты, не подтверждение."""
import os
import subprocess
from core import candidates
os.environ.setdefault('OPENCV_IO_MAX_IMAGE_PIXELS','16000000')
MAX_IMAGE=4*1024*1024


def decode(photo):
    import cv2,numpy as np
    if not isinstance(photo,(bytes,bytearray)) or not 0<len(photo)<=MAX_IMAGE:raise ValueError('Файл изображения должен быть до 4 МБ.')
    try:image=cv2.imdecode(np.frombuffer(photo,dtype=np.uint8),cv2.IMREAD_COLOR)
    except cv2.error as exc:raise ValueError('Нераспознанный формат фото.') from exc
    if image is None or min(image.shape[:2])<80 or image.shape[0]*image.shape[1]>16_000_000:raise ValueError('Фото нечитаемо или слишком велико/мало.')
    return image


def detect_quad(image):
    import cv2,numpy as np
    h,w=image.shape[:2];scale=min(1.,900/max(h,w));small=cv2.resize(image,None,fx=scale,fy=scale)
    gray=cv2.cvtColor(small,cv2.COLOR_BGR2GRAY);edges=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),45,140)
    contours,_=cv2.findContours(edges,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);area=gray.shape[0]*gray.shape[1];found=[]
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:8]:
        if not .18<=cv2.contourArea(contour)/area<=.96:continue
        poly=cv2.approxPolyDP(contour,.025*cv2.arcLength(contour,True),True)
        if len(poly)==4 and cv2.isContourConvex(poly):found.append(poly.reshape(4,2).astype(np.float32))
    if len(found)!=1:return None
    q=found[0];sm=q.sum(axis=1);df=q[:,1]-q[:,0];order=[np.argmin(sm),np.argmin(df),np.argmax(sm),np.argmax(df)]
    if len(set(order))!=4:return None
    return (q[order]/[small.shape[1]-1,small.shape[0]-1]).tolist()


def rectify(image,quad):
    import cv2,numpy as np
    h,w=image.shape[:2]
    if quad is None:return image
    if not isinstance(quad,list) or len(quad)!=4 or any(not isinstance(v,list) or len(v)!=2 for v in quad):raise ValueError('quad: четыре угла TL,TR,BR,BL в долях фото.')
    if any(isinstance(x,bool) or not isinstance(x,(int,float)) for pair in quad for x in pair):raise ValueError('Координаты должны быть числами.')
    q=np.array(quad,np.float32)
    if not np.isfinite(q).all() or q.min()<0 or q.max()>1 or not cv2.isContourConvex(q) or cv2.contourArea(q,oriented=True)<.008:raise ValueError('Неверный контур чека.')
    src=(q*[w-1,h-1]).astype(np.float32)
    width=max(np.linalg.norm(src[1]-src[0]),np.linalg.norm(src[2]-src[3]));height=max(np.linalg.norm(src[3]-src[0]),np.linalg.norm(src[2]-src[1]));scale=min(1.,1800/max(width,height));dw,dh=max(80,round(width*scale)),max(80,round(height*scale))
    dst=np.array([[0,0],[dw-1,0],[dw-1,dh-1],[0,dh-1]],np.float32)
    return cv2.warpPerspective(image,cv2.getPerspectiveTransform(src,dst),(dw,dh))


def prepare(photo,quad=None):
    import cv2,numpy as np
    image=decode(photo);quad=detect_quad(image) if quad is None else quad;image=rectify(image,quad)
    h,w=image.shape[:2];scale=min(1.,1800/max(h,w));image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA) if scale<1 else image
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);span=float(np.percentile(gray,99)-np.percentile(gray,1));spread=float(gray.std());gray=cv2.GaussianBlur(gray,(3,3),0)
    # Адаптивный порог использует локальное окружение; полностью отсутствующий сигнал не реконструируется.
    block=min(41,max(11,(min(gray.shape)//12)|1));binary=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,block,9)
    binary=cv2.copyMakeBorder(binary,24,24,24,24,cv2.BORDER_CONSTANT,value=255)
    return binary,{'contrast_span':round(span,2),'very_low_contrast':span<5 and spread<2.5,'rectified':quad is not None,'threshold_block':block}


def read_ocr(image):
    import cv2
    ok,png=cv2.imencode('.png',image)
    if not ok:raise ValueError('Не удалось подготовить изображение.')
    result=subprocess.run(['tesseract','stdin','stdout','-l','rus+eng','--psm','6'],input=png.tobytes(),capture_output=True,timeout=30,check=True)
    return result.stdout.decode('utf8','replace')


def recognize(photo,quad=None,reader=read_ocr):
    image,meta=prepare(photo,quad)
    if meta['very_low_contrast']:
        return {**candidates(''),**meta,'note':'Очень слабый сигнал. Нужен другой документ; отсутствующий текст не восстанавливается.'}
    try:result=candidates(reader(image))
    except (subprocess.SubprocessError,OSError):result=candidates('');result['note']='OCR не завершился. Оригинал сохранен; проверьте вручную.'
    return {**result,**meta}
