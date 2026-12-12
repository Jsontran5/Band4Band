from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import subprocess

from fastapi.testclient import TestClient
from finance.api import create_app


class InvestmentOrderTests(TestCase):
    def test_order_survives_new_app_and_port_and_keeps_scopes_separate(self):
        with TemporaryDirectory() as folder, patch('finance.plaid_sandbox.urlopen', side_effect=AssertionError('No bank calls')):
            database=Path(folder)/'data/finance.db'
            path='/api/investment-order/live:banking'
            with TestClient(create_app(database),base_url='http://127.0.0.1:50100',headers={'x-finance-request':'1'}) as client:
                self.assertEqual(client.get(path).json(),{'account_ids':[]})
                saved=client.put(path,json={'account_ids':['fixture-b','fixture-a','fixture-b']})
                self.assertEqual(saved.status_code,200,saved.text)
                self.assertEqual(saved.json(),{'account_ids':['fixture-b','fixture-a']})
                self.assertEqual(client.get('/api/investment-order/sandbox:investments').json(),{'account_ids':[]})
                self.assertEqual(client.put(path,json={'account_ids':['x'*513]}).status_code,422)
                self.assertEqual(client.put(path,json={'account_ids':['x']*1001}).status_code,422)
                self.assertEqual(client.get('/api/investment-order/invalid-scope').status_code,422)
            with TestClient(create_app(database),base_url='http://127.0.0.1:50200',headers={'x-finance-request':'1'}) as client:
                self.assertEqual(client.get(path).json(),{'account_ids':['fixture-b','fixture-a']})
                with patch('finance.recovery.atomic_write',side_effect=OSError('synthetic')):
                    self.assertEqual(client.put(path,json={'account_ids':['fixture-a']}).status_code,503)
                self.assertEqual(client.get(path).json(),{'account_ids':['fixture-b','fixture-a']})
                self.assertEqual(client.put(path,json={'account_ids':[]}).json(),{'account_ids':[]})
                self.assertEqual(client.post('/api/app-lock/configure',json={'pin':'246810','confirmation':'246810'}).status_code,200)
                self.assertEqual(client.post('/api/app-lock/lock').status_code,200)
                self.assertEqual(client.get(path).status_code,401)
                self.assertEqual(client.put(path,json={'account_ids':['fixture-a']}).status_code,401)

    def test_default_ranking_custom_override_and_new_accounts(self):
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as output:
            subprocess.run(['node',str(root/'node_modules/typescript/bin/tsc'),str(root/'frontend/investmentAccountOrder.ts'),'--target','ES2022','--module','commonjs','--skipLibCheck','--outDir',output],check=True,capture_output=True)
            script='''const {orderInvestmentAccounts,moveInvestmentAccount}=require(process.argv[1]);
const accounts=[{id:'r',name:'Retirement - Roth 401(k) - Betterment'},
{id:'e',name:'Employer 401(K) PLAN'},
{id:'t',name:'Retirement - Traditional 401(k) - Betterment',subtype:'Roth 401k'},
{id:'i',name:'Robinhood Roth IRA'},
{id:'c',name:'Robinhood Crypto'},
{id:'b',name:'Robinhood individual'}];
console.log(JSON.stringify({defaults:orderInvestmentAccounts(accounts,[]).map(a=>a.id),custom:orderInvestmentAccounts(accounts,['r','missing','b']).map(a=>a.id),moved:moveInvestmentAccount(['b','c','i'],'i',-1)}));'''
            result=json.loads(subprocess.check_output(['node','-e',script,str(Path(output)/'investmentAccountOrder.js')],text=True))
            self.assertEqual(result['defaults'],['b','c','i','t','e','r'])
            self.assertEqual(result['custom'],['r','b','c','i','t','e'])
            self.assertEqual(result['moved'],['b','i','c'])

    def test_default_order_custom_order_and_new_account_membership(self):
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            subprocess.run(['node',str(root/'node_modules/typescript/bin/tsc'),str(root/'frontend/investmentAccountOrder.ts'),'--target','ES2022','--module','commonjs','--skipLibCheck','--outDir',folder],check=True,capture_output=True)
            script=r"""
const {readInvestmentOrder:read,orderInvestmentAccounts:sort,moveInvestmentAccount:move}=require(process.argv[1]);
const accounts=[{id:'f',name:'401k · Fidelity'},{id:'r',name:'Robinhood Roth IRA'},{id:'c',name:'Robinhood Crypto'},{id:'b',name:'Brokerage'}];
const initial=sort(accounts,[]).map(a=>a.id),changed=move(initial,'f',-1),custom=sort(accounts,changed).map(a=>a.id);
console.log(JSON.stringify({initial,changed,custom,original:accounts.map(a=>a.id),
 roundtrip:read(JSON.stringify(changed)),bad:read('{'),wrong:read('{}'),dedup:read('["r","r",null,7,"c"]'),
 old:sort([...accounts,{id:'n',name:'New account'}],['missing','r','f']).map(a=>a.id),
 boundary:move(initial,'c',-1),unknown:move(initial,'missing',1)}));
"""
            result=json.loads(subprocess.check_output(['node','-e',script,str(Path(folder)/'investmentAccountOrder.js')],text=True))
        self.assertEqual(result['initial'],['c','r','f','b'])
        self.assertEqual(result['changed'],['c','f','r','b'])
        self.assertEqual(result['custom'],result['changed'])
        self.assertEqual(result['roundtrip'],result['changed'])
        self.assertEqual(result['original'],['f','r','c','b'])
        self.assertEqual(result['bad'],[])
        self.assertEqual(result['wrong'],[])
        self.assertEqual(result['dedup'],['r','c'])
        self.assertEqual(result['old'],['r','f','c','b','n'])
        self.assertEqual(result['boundary'],result['initial'])
        self.assertEqual(result['unknown'],result['initial'])
