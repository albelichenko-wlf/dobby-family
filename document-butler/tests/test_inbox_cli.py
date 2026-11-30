import json, subprocess, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class CliTests(unittest.TestCase):
    def test_monitor_zero_candidates_does_not_wake_agent(self):
        sys.path.insert(0,str(ROOT/'scripts'))
        import inbox
        self.assertTrue(hasattr(inbox,'monitor_output'))
        self.assertEqual(inbox.monitor_output({'queued_count':0,'receipts':[],'has_more':True}),{'wakeAgent':False})
        result=inbox.monitor_output({'queued_count':1,'receipts':['/private/receipt.json'],'has_more':False})
        self.assertTrue(result['wakeAgent'])
        self.assertEqual(result['context']['receipts'],['/private/receipt.json'])

    def test_cli_help_and_migration_plan_offline(self):
        result=subprocess.run([sys.executable,str(ROOT/'scripts/inbox.py'),'--help'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('migrate-plan',result.stdout)
        plan=subprocess.run([sys.executable,str(ROOT/'scripts/inbox.py'),'migrate-plan'],capture_output=True,text=True)
        self.assertEqual(plan.returncode,0,plan.stderr)
        self.assertFalse(json.loads(plan.stdout)['primary_changes'])
        self.assertEqual(json.loads(plan.stdout)['remote_executed'],False)
