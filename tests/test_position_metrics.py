"""Exercise derived holding metrics without provider calls or user data."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase


class PositionMetricsTests(TestCase):
    def test_basis_returns_and_scoped_currency_weights(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            subprocess.run(['node', str(root/'node_modules/typescript/bin/tsc'), str(root/'frontend/positionMetrics.ts'),
                            '--target', 'ES2022', '--module', 'commonjs', '--skipLibCheck', '--outDir', folder], check=True, capture_output=True)
            script = r"""
const {positionMetrics:m,positiveUsdHoldings:total}=require(process.argv[1]);
const p={cash_equivalent:false,currency:'USD',quantity:'2.5',value_minor:3000,cost_basis_minor:2500,gain_minor:500};
const cash={...p,cash_equivalent:true,value_minor:1000};
const foreign={...p,currency:'EUR',value_minor:9000};
const short={...p,quantity:-1,value_minor:-200};
const selected=[p,cash,foreign,short,{...short,value_minor:400},{...p,value_minor:null}];
console.log(JSON.stringify({normal:m(p,total(selected)),crypto:m({...p,quantity:'0.25'},4000),cash:m(cash,total(selected)),foreign:m(foreign,total(selected)),short:m(short,total(selected)),
 missing:m({...p,cost_basis_minor:null,gain_minor:null},4000),zeroBasis:m({...p,cost_basis_minor:0,gain_minor:3000},4000),
 loss:m({...p,gain_minor:-500},4000),zeroUnits:m({...p,quantity:0},4000),blank:m({...p,quantity:' '},4000),
 invalid:m({...p,quantity:'Infinity'},4000),yen:m({...p,currency:'JPY'},4000),empty:m(p,0),
 selectedTotal:total(selected),otherScope:m(p,total([p])),unsupported:m({...p,currency:'XYZ'},4000)}));
"""
            result=json.loads(subprocess.check_output(['node','-e',script,str(Path(folder)/'positionMetrics.js')],text=True))
        self.assertEqual(result['selectedTotal'],4000)
        self.assertEqual(result['normal'],{'averageCost':10,'gain':500,'gainPercent':20,'weightPercent':75})
        self.assertEqual(result['crypto']['averageCost'],100)
        self.assertEqual(result['crypto']['gainPercent'],20)
        self.assertEqual(result['cash'],{'averageCost':None,'gain':None,'gainPercent':None,'weightPercent':25})
        self.assertIsNone(result['foreign']['weightPercent'])
        self.assertEqual(result['foreign']['averageCost'],10)
        self.assertIsNone(result['short']['averageCost'])
        self.assertIsNone(result['short']['gainPercent'])
        self.assertIsNone(result['short']['weightPercent'])
        self.assertIsNone(result['missing']['averageCost'])
        self.assertEqual(result['zeroBasis']['averageCost'],0)
        self.assertIsNone(result['zeroBasis']['gainPercent'])
        self.assertEqual(result['loss']['gainPercent'],-20)
        for key in ['zeroUnits','blank','invalid','unsupported']:
            self.assertIsNone(result[key]['averageCost'])
        self.assertEqual(result['yen']['averageCost'],1000)
        self.assertIsNone(result['empty']['weightPercent'])
        self.assertEqual(result['otherScope']['weightPercent'],100)
