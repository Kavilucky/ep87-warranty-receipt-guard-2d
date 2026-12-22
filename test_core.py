#!/usr/bin/env python3
"""Офлайн-тесты контрактов архива и Telegram; реальные БД и OCR проверяются на VPS."""
from datetime import date,timedelta
import unittest
from unittest.mock import patch,Mock
from core import ident,full_date,serial_key,candidates,confirmed_fields,required_docs,notice
from bot import upload_command,confirm_command,dispatch
from ocr import recognize
import subprocess

TODAY=date(2026,12,22)

def fields(**changes):
    f={'name':'DEMO COFFEE','serial':'CF-A104','purchase_date':'2026-01-15','warranty_end':'2027-01-15','verified':True};f.update(changes);return f

def parent():return {'purchase_date':date(2026,1,15),'serial_key':'cf-a104','replacement_date':None}

class CoreTests(unittest.TestCase):
    def test_id(self):self.assertEqual(ident('demo-01'),'demo-01')
    def test_bad_ids(self):
        for x in (None,'','../a','a b','x'*41,'тест'):
            with self.subTest(x=x),self.assertRaises(ValueError):ident(x)
    def test_full_date(self):self.assertEqual(full_date('2027-01-15'),date(2027,1,15))
    def test_bad_date(self):
        for x in ('15.01.2027','2027-02-29','2027-1-1','2027-01',None):
            with self.subTest(x=x),self.assertRaises(ValueError):full_date(x)
    def test_leap(self):self.assertEqual(full_date('2028-02-29'),date(2028,2,29))
    def test_serial_preserves_symbols(self):self.assertEqual(serial_key('  CF-0A/104  '),'cf-0a/104')
    def test_different_serials(self):self.assertNotEqual(serial_key('CF-A104'),serial_key('CFA104'))
    def test_date_candidates(self):self.assertEqual(candidates('15.01.2026 2027-01-15 15.01.2026')['dates'],['2026-01-15','2027-01-15'])
    def test_date_invalid(self):self.assertEqual(candidates('31.02.2026 15.01.202? 01.2027')['dates'],[])
    def test_serial_candidates(self):self.assertEqual(candidates('S/N CF-A104\nSERIAL CF-B209\nS/N CF-A104')['serial_candidates'],['CF-A104','CF-B209'])
    def test_empty(self):self.assertTrue(candidates('')['requires_confirmation']);self.assertEqual(candidates('')['dates'],[])
    def test_no_guessed_expiry(self):self.assertNotIn('warranty_end',candidates('15.01.2026 12.01.2027'))
    def test_original_confirm(self):
        r=confirmed_fields(fields(),today=TODAY);self.assertEqual(r['serial_key'],'cf-a104');self.assertEqual(r['warranty_end'],date(2027,1,15));self.assertIsNone(r['replacement_date'])
    def test_confirm_required(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(verified=False),today=TODAY)
    def test_confirm_future_purchase(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(purchase_date='2027-01-01'),today=TODAY)
    def test_end_before_purchase(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(warranty_end='2025-01-01'),today=TODAY)
    def test_replacement_date_on_root(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(replacement_date='2026-12-10'),today=TODAY)
    def test_new_device(self):
        r=confirmed_fields(fields(serial='CF-B209',replacement_date='2026-12-15',warranty_end='2027-12-15'),parent(),TODAY);self.assertEqual(r['purchase_date'],date(2026,1,15));self.assertEqual(r['replacement_date'],date(2026,12,15));self.assertEqual(r['warranty_end'],date(2027,12,15))
    def test_keep_original_date(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(serial='CF-B209',purchase_date='2026-12-15',replacement_date='2026-12-15'),parent(),TODAY)
    def test_same_serial_not_replacement(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(replacement_date='2026-12-15'),parent(),TODAY)
    def test_child_requires_date(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(serial='CF-B209'),parent(),TODAY)
    def test_future_replacement(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(serial='CF-B209',replacement_date='2027-01-01'),parent(),TODAY)
    def test_replacement_end_before_date(self):
        with self.assertRaises(ValueError):confirmed_fields(fields(serial='CF-B209',replacement_date='2026-12-15',warranty_end='2026-11-15'),parent(),TODAY)
    def test_replacement_before_previous(self):
        p=parent();p['replacement_date']=date(2026,12,20)
        with self.assertRaises(ValueError):confirmed_fields(fields(serial='CF-B209',replacement_date='2026-12-15'),p,TODAY)
    def test_docs_original(self):self.assertEqual(required_docs(None),{'receipt','serial'})
    def test_docs_child(self):self.assertEqual(required_docs(parent()),{'replacement','serial'})
    def test_14_days(self):self.assertIn('14 дн.',notice(TODAY+timedelta(days=14),TODAY))
    def test_15_days(self):self.assertIsNone(notice(TODAY+timedelta(days=15),TODAY))
    def test_late_reminder(self):self.assertIn('2 дн.',notice(TODAY+timedelta(days=2),TODAY))
    def test_deadline_today(self):self.assertIn('0 дн.',notice(TODAY,TODAY))
    def test_expired(self):self.assertIsNone(notice(TODAY-timedelta(days=1),TODAY))

class OcrContractTests(unittest.TestCase):
    def test_ocr_candidates(self):
        with patch('ocr.prepare',return_value=(object(),{'very_low_contrast':False,'rectified':True})):
            r=recognize(b'x',reader=lambda im:'15.01.2026\nS/N CF-A104');self.assertEqual(r['dates'],['2026-01-15']);self.assertTrue(r['requires_confirmation'])
    def test_blank_does_not_read(self):
        reader=Mock()
        with patch('ocr.prepare',return_value=(object(),{'very_low_contrast':True,'rectified':False})):
            r=recognize(b'x',reader=reader);self.assertEqual(r['dates'],[]);reader.assert_not_called()
    def test_ocr_failure_preserves_unknown(self):
        with patch('ocr.prepare',return_value=(object(),{'very_low_contrast':False,'rectified':False})):
            r=recognize(b'x',reader=Mock(side_effect=subprocess.TimeoutExpired('tesseract',30)));self.assertTrue(r['requires_confirmation']);self.assertEqual(r['dates'],[])

class BotTests(unittest.TestCase):
    def test_upload_receipt(self):self.assertEqual(upload_command('/receipt demo-a'),('demo-a','receipt',None))
    def test_upload_replacement(self):self.assertEqual(upload_command('/replacement new old'),('new','replacement','old'))
    def test_bad_upload(self):
        with self.assertRaises(ValueError):upload_command('/replacement new')
    def test_confirm_parse(self):
        rid,body=confirm_command('/confirm demo | COFFEE | CF-A104 | 2026-01-15 | 2027-01-15');self.assertEqual(rid,'demo');self.assertTrue(body['verified'])
    def test_confirm_child_parse(self):
        _,body=confirm_command('/confirm new | COFFEE | CF-B209 | 2026-01-15 | 2027-01-15 | 2026-12-15');self.assertEqual(body['replacement_date'],'2026-12-15')
    def test_unpermitted_chat(self):
        client=Mock();self.assertEqual(dispatch({'message':{'chat':{'type':'private','id':9},'text':'/history x'}},8,client,{}),'ignored');client.call.assert_not_called()
    def test_group_ignored(self):
        client=Mock();self.assertEqual(dispatch({'message':{'chat':{'type':'group','id':8}}},8,client,{}),'ignored');client.call.assert_not_called()
    def test_document_upload(self):
        client=Mock();client.download.return_value=b'photo';api={'upload':Mock(return_value={'id':'a','document_id':1,'ocr':candidates('')})};r=dispatch({'message':{'chat':{'type':'private','id':8},'document':{'file_id':'demo'},'caption':'/receipt a'}},8,client,api);self.assertEqual(r,'document');api['upload'].assert_called_once_with('a','receipt',b'photo',None)
    def test_confirm_dispatch(self):
        client=Mock();api={'confirm':Mock(return_value={'id':'a','name':'COFFEE','serial':'A104','warranty_end':'2027-01-15'})};r=dispatch({'message':{'chat':{'type':'private','id':8},'text':'/confirm a | COFFEE | CF-A104 | 2026-01-15 | 2027-01-15'}},8,client,api);self.assertEqual(r,'confirmed');self.assertTrue(api['confirm'].call_args.args[1]['verified'])
    def test_history(self):
        client=Mock();api={'history':Mock(return_value={'records':[{'id':'a','state':'active','parent_id':None,'name':'COFFEE','serial':'A104','warranty_end':'2027-01-15','documents':[{'kind':'receipt','document_id':7}]}]})};self.assertEqual(dispatch({'message':{'chat':{'type':'private','id':8},'text':'/history a'}},8,client,api),'history');self.assertIn('receipt #7',client.call.call_args.args[1]['text'])
    def test_document_read(self):
        client=Mock();row={'document_id':7,'photo':b'data'};api={'document':Mock(return_value=row)};self.assertEqual(dispatch({'message':{'chat':{'type':'private','id':8},'text':'/doc 7'}},8,client,api),'download');client.send_original.assert_called_once_with(8,row)

if __name__=='__main__':unittest.main()
