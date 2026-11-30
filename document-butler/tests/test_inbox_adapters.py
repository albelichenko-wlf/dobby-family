import unittest, sys, tempfile, json
from pathlib import Path
from unittest.mock import MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from google_clients import GoogleDrive, GooglePhotoSheets
from butler import Closed

class AdapterTests(unittest.TestCase):
    def test_hash_lookup_bounded_and_children(self):
        service=MagicMock(); service.files().list().execute.return_value={'files':[]}
        drive=GoogleDrive(service)
        self.assertTrue(hasattr(drive,'by_hash'))
        self.assertEqual(drive.by_hash('a'*64),[])
        self.assertIn('sha256',service.files().list.call_args.kwargs['q'])
        self.assertEqual(drive.children('folder1'),[])
        with self.assertRaises(Closed): drive.by_hash("bad'")

    def test_versioned_migration_repeat_and_no_primary_overwrite(self):
        from inbox_archive import SOURCE_HEADER
        service=MagicMock(); sheets=GooglePhotoSheets(service)
        self.assertTrue(hasattr(sheets,'migration_plan'))
        api=service.spreadsheets(); values=api.values()
        api.get().execute.return_value={'sheets':[{'properties':{'index':0,'title':'Old'}}]}
        plan=sheets.migration_plan('registry')
        self.assertEqual(plan['tab'],'Sources_v04'); api.batchUpdate.assert_not_called()
        with self.assertRaises(Closed): sheets.migrate_sources('registry',authorized=False)
        # Fake service reflects the add-tab and header writes only.
        def add(**kw):
            api.get().execute.return_value={'sheets':[{'properties':{'index':0,'title':'Old'}},{'properties':{'index':1,'title':'Sources_v04'}}]}
            return MagicMock()
        api.batchUpdate.side_effect=add
        values.get().execute.return_value={'values':[]}
        def update(**kw):
            values.get().execute.return_value={'values':kw['body']['values']}; return MagicMock()
        values.update.side_effect=update
        sheets.migrate_sources('registry',authorized=True)
        calls=values.update.call_count
        sheets.migrate_sources('registry',authorized=True)
        self.assertEqual(values.update.call_count,calls)
        self.assertEqual(sheets.read_sources('registry'),[SOURCE_HEADER])
        self.assertTrue(all('Sources_v04' in c.kwargs['range'] for c in values.update.call_args_list))
        values.get().execute.return_value={'values':[['unexpected header']]}
        with self.assertRaises(Closed): sheets.migrate_sources('registry',authorized=True)
