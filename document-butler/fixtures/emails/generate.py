"""Reproduce fictional email fixtures; no private data or network."""
from email.message import EmailMessage
from email import policy
from pathlib import Path

HERE=Path(__file__).resolve().parent

def generate():
    for name in ('pdf-forward','body-forward'):
        inner=EmailMessage(policy=policy.SMTP)
        inner['From']='school@example.invalid'; inner['To']='parent@example.invalid'
        inner['Date']='Mon, 30 Nov 2026 09:00:00 +0000'; inner['Subject']='Fictional document '+name
        if name=='pdf-forward':
            inner.set_content('Fictional test only. Attached is the synthetic invoice. No payment is due.')
            inner.add_attachment((HERE.parent/'synthetic-invoice.pdf').read_bytes(),maintype='application',subtype='pdf',filename='synthetic-invoice.pdf')
            inner.set_boundary('fictional-inner-pdf-v04')
        else:
            inner.set_content('FICTIONAL BODY-ONLY INVOICE - TEST ONLY\nFictional River Supplies\nInvoice date: 2026-11-30\nReference: BODY-INV-004\nSchool stationery supplies: EUR 45.60\nTotal amount: 45.60\nCurrency: EUR\nDue date: 2026-12-14\nSynthetic example only; not a real payment request.\n')
        outer=EmailMessage(policy=policy.SMTP)
        outer['From']='parent@example.invalid'; outer['To']='butler@example.invalid'
        outer['Subject']='Fwd: fictional document'; outer['Date']='Mon, 30 Nov 2026 10:00:00 +0000'
        outer['Message-ID']='<'+name+'@example.invalid>'
        outer.set_content('Manually forwarding this fictional document for the family archive.')
        outer.add_attachment(inner); outer.set_boundary('fictional-outer-'+name+'-v04')
        (HERE/(name+'.eml')).write_bytes(outer.as_bytes())

if __name__=='__main__': generate()
