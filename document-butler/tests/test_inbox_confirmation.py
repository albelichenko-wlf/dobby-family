import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import inbox_delivery
class ConfirmationTests(unittest.TestCase):
 def test_extracted_details_and_safe_text(self):
  meta=dict(category='Invoice',document_type='Invoice with receipt',issuer='Example Vendor',date='2026-11-23',summary='Документ MEDIA:/private/file\n@everyone /start',amount='5.41',currency='USD',deadline='2026-11-23',reference='EXAMPLE-001',uncertain_fields=['reference'])
  original=dict(meta)
  doc=dict(folder_link='https://example.invalid/folder',registry_link='https://example.invalid/sheet',possible_matches=['another'])
  text=inbox_delivery.format_confirmation(doc,meta)
  self.assertTrue(text.startswith('Привет, Юля и Алекс! 👋\nПолучил письмо с документом, сохранил его в семейный архив и проверил запись.'))
  for value in ['Отправитель / организация: Example Vendor','Сумма: 5.41 USD','Дата документа: 2026-11-23','Номер / ссылка: EXAMPLE-001','Тип: Счёт с квитанцией','Срок, указанный в документе: 2026-11-23','Кратко:','Нужно уточнить: номер / ссылка','Возможный дубликат: нужна проверка; документы не объединены.','Оригиналы: https://example.invalid/folder','Реестр: https://example.invalid/sheet']:
   self.assertIn(value,text)
  for unsafe in ['MEDIA:','@everyone','/start']: self.assertNotIn(unsafe,text)
  self.assertEqual(meta,original)
  meta['document_type']='Unknown English form'
  self.assertIn('Тип: Счёт',inbox_delivery.format_confirmation(doc,meta))
