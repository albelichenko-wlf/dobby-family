import contextlib,io,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
class RuntimeTests(unittest.TestCase):
 def test_runtime_contract(self):
  import importlib.util
  self.assertIsNotNone(importlib.util.find_spec('inbox_runtime'),'runtime wrapper missing')
  import inbox_runtime as runtime
  with tempfile.TemporaryDirectory() as tmp:
   home=Path(tmp); config=home/'family-inbox/config.json'; config.parent.mkdir(); config.write_text(json.dumps({'enabled':False,'account':'private@example.invalid'})); config.chmod(0o600)
   with patch.dict(os.environ,{'HERMES_HOME':tmp}),patch('inbox_runtime.subprocess.run') as run:
    out=io.StringIO()
    with contextlib.redirect_stdout(out): self.assertEqual(runtime.main(['poll']),0)
    self.assertEqual(json.loads(out.getvalue()),{'wakeAgent':False}); run.assert_not_called()
    with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(runtime.main(['prepare','--receipt','private']),1)
    for bad in [['migrate-apply'],['poll','--config','secret']]:
     with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as exc: runtime.main(bad)
     self.assertEqual(exc.exception.code,2)
    config.write_text(json.dumps({'enabled':True,'account':'private@example.invalid'})); config.chmod(0o644)
    with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(runtime.main(['poll']),1)
    run.assert_not_called(); config.chmod(0o600)
    run.return_value.returncode=7
    before=os.environ.get('DOBBY_DOCUMENT_ACCOUNT')
    self.assertEqual(runtime.main(['poll']),7)
    args,kwargs=run.call_args
    self.assertEqual(args[0][-3:],['--max-pages','1','--monitor'])
    self.assertEqual(kwargs['env']['DOBBY_DOCUMENT_ACCOUNT'],'private@example.invalid')
    self.assertEqual(os.environ.get('DOBBY_DOCUMENT_ACCOUNT'),before)
    for command in ('prepare','process','finalize','notify'):
     argv=[command,'--receipt','receipt']+(['--metadata','decision'] if command=='finalize' else [])
     self.assertEqual(runtime.main(argv),7)
     child=run.call_args.args[0]; self.assertEqual(Path(child[1]).name,'inbox_delivery.py' if command=='notify' else 'inbox.py')
     self.assertEqual(child[2:4],['--config',str(config)])
   config.write_text('{"enabled":false}'); config.chmod(0o600)
   result=subprocess.run([sys.executable,str(Path(runtime.__file__)),'poll'],env={**os.environ,'HERMES_HOME':tmp},capture_output=True,text=True)
   self.assertEqual(result.returncode,0); self.assertEqual(json.loads(result.stdout),{'wakeAgent':False}); self.assertEqual(result.stderr,'')
