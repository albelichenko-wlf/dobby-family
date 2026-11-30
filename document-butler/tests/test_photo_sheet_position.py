"""Offline SDK regressions for exact photo registry row placement."""
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from butler import Closed
from google_clients import GooglePhotoSheets


def registry_row(key='invoice', category='Invoice'):
    return ['photo-v03-test:doc:' + key, category, category, '', '', '=literal',
            '', '', '', '+reference', '[]', '["https://example.invalid/image"]',
            'https://example.invalid/folder']


class PhotoSheetPositionTests(unittest.TestCase):
    def setUp(self):
        self.service = MagicMock()
        self.api = self.service.spreadsheets()
        self.api.get.return_value.execute.return_value = {
            'sheets': [{'properties': {'index': 0, 'title': "Photo's registry"}}]}
        self.values = self.api.values()
        self.values.get.return_value.execute.return_value = {}
        self.adapter = GooglePhotoSheets(self.service)

    def test_blank_invoice_then_school_use_exact_raw_ranges(self):
        invoice = registry_row()
        school = registry_row('school', 'School')
        school[5] = '@literal'
        school[9] = '-literal'
        self.values.get.return_value.execute.side_effect = [{}, {'values': [invoice]}]
        self.adapter.append('sheet', invoice)
        self.adapter.append('sheet', school)
        self.assertEqual(self.values.update.call_args_list, [
            call(spreadsheetId='sheet', range="'Photo''s registry'!A1:M1",
                 valueInputOption='RAW', body={'majorDimension': 'ROWS', 'values': [invoice]}),
            call(spreadsheetId='sheet', range="'Photo''s registry'!A2:M2",
                 valueInputOption='RAW', body={'majorDimension': 'ROWS', 'values': [school]})])
        self.values.append.assert_not_called()
        self.values.get.assert_called_with(spreadsheetId='sheet', range="'Photo''s registry'",
                                           majorDimension='ROWS', valueRenderOption='FORMULA')
        self.values.update.return_value.execute.assert_called_with(num_retries=0)

    def test_damaged_or_noncontiguous_rows_refuse_any_write(self):
        good = registry_row()
        damaged = [
            [good, [''] * 9 + registry_row('school', 'School')],
            [good, [], registry_row('school', 'School')],
            [[], good], [good[:6]], [good + ['unexpected']],
            [good, [''] * 13 + ['occupied outside schema']],
            [['', 'Invoice'] + good[2:]],
            [[good[0], ''] + good[2:]],
            [good, good],
            [good, [''] * 13 + ['=""']],
            [[good[0], 'Invoice', 123] + good[3:]],
        ]
        for rows in damaged:
            with self.subTest(rows=rows):
                self.values.get.return_value.execute.return_value = {'values': rows}
                with self.assertRaises(Closed):
                    self.adapter.append('sheet', registry_row('new'))
                self.values.update.assert_not_called()
                self.values.append.assert_not_called()

    def test_uncertain_update_is_reconciled_by_outer_ledger_without_retry(self):
        from test_photo_archive import PhotoTests
        for committed in (True, False):
            with self.subTest(committed=committed):
                fixture = PhotoTests()
                fixture.setUp()
                self.addCleanup(fixture.doCleanups)
                fixture.sheets = self.adapter
                stored = []
                self.values.get.return_value.execute.side_effect = lambda **kwargs: {'values': stored[:]}
                self.values.update.reset_mock()

                def uncertain(**kwargs):
                    if committed:
                        stored.append(self.values.update.call_args.kwargs['body']['values'][0][:])
                    raise TimeoutError('uncertain provider response')

                self.values.update.return_value.execute.side_effect = uncertain
                with self.assertRaises(Closed):
                    fixture.archive()
                if committed:
                    self.assertEqual(fixture.archive()['status'], 'verified')
                else:
                    with self.assertRaises(Closed):
                        fixture.archive()
                self.values.update.assert_called_once()
                self.values.append.assert_not_called()

    def test_duplicate_key_and_invalid_input_refuse_any_write(self):
        good = registry_row()
        self.values.get.return_value.execute.return_value = {'values': [good]}
        for row in (good, good[:-1], good + ['extra'], [None] + good[1:]):
            with self.subTest(row=row), self.assertRaises(Closed):
                self.adapter.append('sheet', row)
        self.values.update.assert_not_called()
        self.values.append.assert_not_called()


if __name__ == '__main__':
    unittest.main()
