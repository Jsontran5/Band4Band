from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase


class CashFlowModelTests(TestCase):
    def test_sankey_conserves_cents_and_tracks_drill_ids(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as output:
            run(['node', str(root/'node_modules/typescript/bin/tsc'), str(root/'frontend/cashFlowModel.ts'),
                 '--target', 'ES2022', '--module', 'commonjs', '--skipLibCheck', '--outDir', output], check=True)
            run(['node', '-e', """
const assert = require('node:assert/strict')
const {cashFlowModel} = require(process.argv[1])
const row = (id,kind,amount_minor,category_id=null) =>
  ({id,kind,amount_minor,category_id,category_name:category_id ? 'Category '+category_id : null})
const rows = [row(1,'income',1000,1),row(2,'expense',450,2),row(3,'refund',50,2),
              row(4,'expense',125,3),row(5,'expense',101,4),row(6,'expense',80),
              row(7,'income',200,5),row(8,'expense',13,6)]
const buckets = {2:'needs',3:'wants',4:'savings',6:'needs'}
const sum = entries => entries.reduce((n,item)=>n+item.amount,0)
function check(input,expected) {
  for (const expanded of [[],['needs'],['needs','income','wants','savings']]) {
    const flow = cashFlowModel(input,buckets,expanded)
    assert.equal(flow.net,expected)
    assert.equal(sum(flow.sources),flow.total)
    assert.equal(sum(flow.destinations),flow.total)
    assert.ok([...flow.sources,...flow.destinations].every(s=>s.amount>0))
  }
  return cashFlowModel(input,buckets,[])
}
const positive=check(rows,481)
assert.deepEqual(positive.sources[0].ids,[1,7])
assert.deepEqual(positive.destinations[0].ids,[2,3,8])
assert.deepEqual(positive.destinations.map(s=>s.amount),[413,125,101,80,481])
const beyond = check(rows.slice(1),-519).sources.at(-1)
assert.equal(beyond.name,'Spending beyond income')
assert.equal(beyond.amount,519)
assert.equal(check([row(1,'expense',21),row(2,'refund',45)],24).sources[0].tone,'refund')
assert.equal(check([row(1,'expense',21),row(2,'refund',21)],0).total,0)
assert.equal(check([],0).total,0)
check([row(1,'income',1),row(2,'expense',1)],0)
""", str(Path(output)/'cashFlowModel.js')], check=True)
