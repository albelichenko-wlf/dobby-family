"""Narrow Google SDK adapters. SDK imports are lazy; no generic token reuse."""
from butler import Closed, SCOPE
import json
import hashlib
import os
from pathlib import Path


def private_home():
    return Path(os.environ.get('HERMES_HOME', str(Path.home() / '.hermes'))) / 'document-butler'


def load_token_data():
    folder = private_home()
    token = folder / 'token.json'
    if folder.is_symlink() or token.is_symlink():
        raise Closed('Symlinked credentials refused')
    if not token.exists():
        raise FileNotFoundError('Separate Butler authorization required')
    if folder.stat().st_mode & 0o077 or token.stat().st_mode & 0o077:
        raise Closed('Credentials require private permissions')
    payload = json.loads(token.read_text())
    if set(payload.get('scopes', [])) != {SCOPE}:
        raise Closed('Unexpected credential scopes')
    if 'granted_scopes' in payload and set(payload['granted_scopes']) != {SCOPE}:
        raise Closed('Unexpected granted scopes')
    return payload

APP = 'family-document-butler-v1'


def build_clients():
    payload = load_token_data()
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    credentials = Credentials.from_authorized_user_info(payload, scopes=[SCOPE])
    drive = build('drive', 'v3', credentials=credentials, cache_discovery=False, num_retries=0)
    sheets = build('sheets', 'v4', credentials=credentials, cache_discovery=False, num_retries=0)
    return GoogleDrive(drive), GoogleSheets(sheets)


class GoogleDrive:
    def __init__(self, service):
        self.service = service

    def account(self):
        return self.service.about().get(fields='user(emailAddress)').execute(num_retries=0)['user']['emailAddress']

    def find(self, key):
        if not key or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:-' for c in key):
            raise Closed('Invalid internal resource key')
        query = "trashed=false and appProperties has { key='butlerApp' and value='" + APP + "' } and appProperties has { key='butlerKey' and value='" + key + "' }"
        result, token = [], None
        while True:
            page = self.service.files().list(q=query, spaces='drive', pageSize=100, pageToken=token,
                fields='nextPageToken,incompleteSearch,files(id)').execute(num_retries=0)
            if page.get('incompleteSearch'):
                raise Closed('Incomplete Drive search')
            for item in page.get('files', []):
                result.append(self.service.files().get(fileId=item['id'], fields='id,name,mimeType,parents,appProperties,trashed,webViewLink').execute(num_retries=0))
            token = page.get('nextPageToken')
            if not token:
                return result

    def create(self, key, name, mime, parent=None, content=None):
        body = {'name':name, 'mimeType':mime, 'appProperties':{'butlerKey':key, 'butlerApp':APP}}
        if parent:
            body['parents'] = [parent]
        kwargs = {}
        if content is not None:
            import io
            from googleapiclient.http import MediaIoBaseUpload
            body['appProperties']['sha256'] = hashlib.sha256(content).hexdigest()
            kwargs['media_body'] = MediaIoBaseUpload(io.BytesIO(content), mimetype=mime, resumable=False)
        return self.service.files().create(body=body, fields='id', **kwargs).execute(num_retries=0)['id']

    def download(self, file_id):
        return self.service.files().get_media(fileId=file_id).execute(num_retries=0)


class GoogleSheets:
    column_range = 'A:K'
    width = 11

    def __init__(self, service):
        self.service = service

    def read(self, sheet_id):
        rows = self.service.spreadsheets().values().get(spreadsheetId=sheet_id, range=self.column_range,
            majorDimension='ROWS', valueRenderOption='UNFORMATTED_VALUE').execute(num_retries=0).get('values', [])
        return [row + [''] * (self.width - len(row)) for row in rows]

    def append(self, sheet_id, row):
        self.service.spreadsheets().values().append(spreadsheetId=sheet_id, range=self.column_range,
            valueInputOption='RAW', insertDataOption='INSERT_ROWS',
            body={'majorDimension':'ROWS', 'values':[row]}).execute(num_retries=0)


class GooglePhotoSheets(GoogleSheets):
    column_range = 'A:M'
    width = 13

    def append(self, sheet_id, row):
        """Write an exact row; caller must hold the photo archive state lock."""
        api = self.service.spreadsheets()
        tabs = api.get(spreadsheetId=sheet_id,
                       fields='sheets(properties(index,title))').execute(num_retries=0)['sheets']
        title = next(tab['properties']['title'] for tab in tabs
                     if tab['properties']['index'] == 0)
        target = "'" + title.replace("'", "''") + "'"
        values = api.values()
        # Read the whole tab, including cells beyond M. FORMULA exposes formulas
        # whose calculated value is empty, so those cells cannot be overwritten.
        rows = values.get(spreadsheetId=sheet_id, range=target,
                          majorDimension='ROWS', valueRenderOption='FORMULA').execute(num_retries=0).get('values', [])
        seen = set()
        for candidate in [*rows, row]:
            if (not isinstance(candidate, list) or len(candidate) != self.width
                    or not all(isinstance(cell, str) for cell in candidate)
                    or not candidate[0] or not candidate[1]
                    or candidate[0] in seen):
                raise Closed('Malformed or noncontiguous photo registry; manual reconciliation required')
            seen.add(candidate[0])
        number = len(rows) + 1
        values.update(spreadsheetId=sheet_id, range=f'{target}!A{number}:M{number}',
                      valueInputOption='RAW',
                      body={'majorDimension': 'ROWS', 'values': [row]}).execute(num_retries=0)
