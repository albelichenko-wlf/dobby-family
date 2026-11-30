"""Shared readback-verified operations, using the existing photo ledger."""
import hashlib
from butler import Closed, save_ledger

class ArchiveSession:
    def __init__(self, drive, directory, ledger):
        self.drive, self.directory, self.ledger = drive, directory, ledger

    def save(self): save_ledger(self.directory,self.ledger)

    def resource(self,key,name,mime,parent=None,content=None,existing_only=False):
        found=self.drive.find(key)
        if len(found)>1: raise Closed('Ambiguous Drive resource')
        if not found:
            if existing_only: raise Closed('Existing archive adoption required')
            if key in self.ledger: raise Closed('Unresolved Drive write; do not retry')
            self.ledger[key]='pending'; self.save()
            try:
                self.ledger[key]=self.drive.create(key,name,mime,parent,content); self.save()
            except Exception: raise Closed('Uncertain Drive write; reconcile on next run') from None
            found=self.drive.find(key)
        if len(found)!=1: raise Closed('Drive write not verified')
        item=found[0]
        if item.get('trashed') or item.get('mimeType')!=mime or (parent and item.get('parents')!=[parent]):
            raise Closed('Drive resource type or location changed')
        if key in self.ledger and self.ledger[key] not in ('pending',item['id']): raise Closed('Drive identity changed')
        if not isinstance(item.get('webViewLink'),str) or not item['webViewLink'].startswith('https://'): raise Closed('Drive API link missing')
        if content is not None and hashlib.sha256(self.drive.download(item['id'])).digest()!=hashlib.sha256(content).digest():
            raise Closed('Archived bytes do not match original')
        self.ledger[key]=item['id']; self.save()
        return item

    def row(self,key,row,read,append):
        rows=[r for r in read() if r and r[0]==row[0]]
        if not rows:
            if key in self.ledger: raise Closed('Unresolved registry write; do not retry')
            self.ledger[key]='pending'; self.save()
            try: append(row)
            except Exception: raise Closed('Uncertain registry write; reconcile on next run') from None
            rows=[r for r in read() if r and r[0]==row[0]]
        if rows != [row]: raise Closed('Registry row not verified')
        self.ledger[key]='verified'; self.save()
