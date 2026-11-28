import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase


class InvestmentOrderTests(TestCase):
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
