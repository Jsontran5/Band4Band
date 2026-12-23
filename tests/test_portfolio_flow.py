from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase


class PortfolioFlowTests(TestCase):
    def test_selected_allocations_and_shared_securities(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as output:
            run(['node', str(root/'node_modules/typescript/bin/tsc'), str(root/'frontend/portfolioFlow.ts'),
                 '--target', 'ES2022', '--module', 'commonjs', '--skipLibCheck', '--outDir', output], check=True)
            run(['node', '-e', """
const assert=require('node:assert/strict')
const {portfolioFlow}=require(process.argv[1])
const owners=['a','b','c'].map(id=>({id,name:id}))
function position(account_id,security_id,value_minor,asset='ETF') {
  return {account_id,security_id,value_minor,asset,currency:'USD',quantity:1,name:security_id,ticker:'ABC'}
}
const rows=[position('a','shared',200),position('b','shared',300),position('b','cash',51,'Cash'),
  position('a','missing',null),position('a','negative',-10),position('a','zero',0),
  {...position('a','euro',20),currency:'EUR'},{...position('b','short',20),quantity:-1},
  ...[1,2,3,4,5].map(n=>position('a','fund'+n,n))]
for (const detail of [true,false]) for(const all of [true,false]){
  const flow=portfolioFlow(owners,rows,detail,all)
  assert.equal(flow.total,566)
  assert.deepEqual(flow.owners.map(a=>a.amount),[215,351])
  assert.deepEqual(flow.assets.map(a=>a.amount),[515,51])
  assert.equal(flow.links.length,detail?2:1)
  for(const stage of flow.links) {
    assert.equal(stage.reduce((n,e)=>n+e.amount,0),566)
    for(const side of ['a','b']) for(const node of new Set(stage.map(e=>e[side]))) {
      assert.equal(stage.filter(e=>e[side]===node).reduce((n,e)=>n+e.amount,0),node.amount)
    }
  }
  if(detail){
    assert.equal(flow.securities[0].amount,500)
    assert.equal(flow.securities[0].rows.length,2)
    assert.equal(flow.securities.length,all?7:5)
  }
}
assert.equal(portfolioFlow([owners[0]],rows,true,false).total,215)
assert.equal(portfolioFlow([owners[2]],rows,true,false).total,0)
""", str(Path(output)/'portfolioFlow.js')], check=True)
