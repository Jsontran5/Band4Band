from datetime import date
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from fastapi import FastAPI
from finance.analytics import analytics_router
from finance.api import create_app
from finance.db import connect
from finance.plaid_sandbox import save_accounts, save_transactions
from finance.spending import spending_report
from tests.test_spending import entry


class RangeReports(TestCase):
    def test_all_saved_includes_today_and_ahead_dated_bank_entries(self):
        today=date.today()
        from datetime import timedelta
        tomorrow=today+timedelta(days=1)
        rows=[entry(1,today.isoformat(),100),entry(2,tomorrow.isoformat(),200),
              entry(3,tomorrow.isoformat(),300,pending=1),
              entry(4,tomorrow.isoformat(),400,'income'),entry(5,tomorrow.isoformat(),999,'transfer')]
        with TemporaryDirectory() as temporary:
            database=Path(temporary)/'report.db'
            database.touch()
            app=FastAPI()
            app.include_router(analytics_router(database,lambda db,month: rows))
            with TestClient(app) as client:
                for measure,expected in [('spending',600),('income',400),('cashflow',-200)]:
                    report=client.get('/analytics',params={'month':today.strftime('%Y-%m'),'all_time':'true','status':'all','measure':measure}).json()
                    self.assertEqual(report['net_minor'],expected)
                    self.assertEqual(report['range_end'],tomorrow.isoformat())
                    self.assertIsNone(report['previous_minor'])
                    self.assertEqual(sum(p['net_minor'] or 0 for p in report['daily']),expected)
                query={'month':today.strftime('%Y-%m'),'start':tomorrow.isoformat(),'end':tomorrow.isoformat(),'status':'all'}
                custom=client.get('/analytics',params=query)
                self.assertEqual(custom.status_code,200,custom.text)
                self.assertEqual(custom.json()['eligible_ids'],[2,3])
                query.update(start=today.isoformat(),end=today.isoformat())
                self.assertEqual(client.get('/analytics',params=query).json()['eligible_ids'],[1])

    def test_cross_month_refunds_pending_filters_and_comparison(self):
        rows = [entry(1,'2024-01-15',1000), entry(2,'2024-02-29',300,'refund'),
                entry(3,'2024-03-01',500,pending=1), entry(4,'2024-01-14',200),
                entry(5,'2024-03-02',900), entry(6,'2024-02-01',200,'transfer'),
                entry(7,'2024-02-01',300,currency='EUR'), entry(8,'2024-02-01',500,removed=1),
                entry(9,'2024-02-01',100,'income'), entry(10,'2024-02-02',100,needs_review=1)]
        report = spending_report(rows,rows,'2024-03',date(2026,1,1),start=date(2024,1,15),end=date(2024,3,1),status='all')
        self.assertEqual(report['net_minor'],1200)
        self.assertEqual(report['eligible_ids'],[1,2,3])
        self.assertEqual(report['posted_minor'],700)
        self.assertEqual(report['pending_minor'],500)
        self.assertEqual(report['elapsed_days'],47)
        self.assertEqual(report['daily'][-1]['date'],'2024-03-01')
        self.assertEqual(sum(x['net_minor'] for x in report['periods']),report['net_minor'])
        self.assertEqual(sum(x['net_minor'] for x in report['categories']),report['net_minor'])
        self.assertEqual(report['previous_minor'],200)
        cash = spending_report(rows,[],'2024-03',date(2026,1,1),start=date(2024,1,15),end=date(2024,3,1),status='all',measure='cashflow')
        self.assertEqual(cash['net_minor'],-1100)
        self.assertEqual(cash['income_minor']-cash['spending_minor'],cash['net_minor'])

    def test_long_ranges_use_month_end_points_and_earliest_date_is_safe(self):
        rows=[entry(1,'2024-02-29',100),entry(2,'2024-07-01',200)]
        report=spending_report(rows,[],'2024-12',date(2026,1,1),start=date(2024,1,1),end=date(2024,12,31))
        self.assertEqual(report['point_interval'],'month')
        self.assertEqual(len(report['daily']),12)
        self.assertEqual(report['daily'][1]['date'],'2024-02-29')
        self.assertEqual(report['daily'][-1]['cumulative_minor'],300)
        early=spending_report([],[],'0001-01',date(2026,1,1),start=date(1,1,1),end=date(1,1,1))
        self.assertIsNone(early['comparison_start'])

    def test_api_category_account_dates_and_full_transaction_rows(self):
        with TemporaryDirectory() as temporary, patch('finance.plaid_sandbox.urlopen', side_effect=AssertionError('No bank calls')):
            database=Path(temporary)/'data/finance.db'
            with TestClient(create_app(database),base_url='http://127.0.0.1',headers={'x-finance-request':'1'}) as client:
                account=client.post('/api/accounts',json={'name':'Fixture cash','kind':'checking','opening_balance_minor':0,'date':'2024-01-01'}).json()['id']
                category=client.post('/api/categories',json={'name':'Fixture gas','kind':'expense'}).json()['id']
                for day,amount in [('2024-01-14',900),('2024-01-15',100),('2024-02-29',200),('2024-03-01',300),('2024-03-02',900)]:
                    self.assertEqual(client.post('/api/transactions',json={'account_id':account,'category_id':category,'kind':'expense','date':day,'amount_minor':amount,'merchant':'Fixture pump'}).status_code,201)
                url=f'/api/analytics?month=2024-03&start=2024-01-15&end=2024-03-01&category={category}&account={account}'
                result=client.get(url)
                self.assertEqual(result.status_code,200,result.text)
                report=result.json()
                self.assertEqual(report['net_minor'],600)
                self.assertEqual(len(report['transactions']),3)
                self.assertEqual(set(report['eligible_ids']),{tx['id'] for tx in report['transactions']})
                self.assertEqual(report['previous_minor'],900)
                self.assertNotIn('budget_buckets', report)
                self.assertEqual(client.get(url+'&measure=cashflow').json()['budget_buckets'], {str(category):'needs'})
                with connect(database, write=True) as db:
                    db.execute("INSERT OR REPLACE INTO budget_categories(category_id,group_name,bucket) VALUES (?,'Travel','wants')", (category,))
                self.assertEqual(client.get(url+'&measure=cashflow').json()['budget_buckets'], {str(category):'wants'})
                self.assertEqual(client.get('/api/overview?month=2024-03').json()['budget_buckets'], {str(category):'wants'})
                all_time=client.get(f'/api/analytics?month=2024-03&all_time=true&category={category}').json()
                self.assertEqual(all_time['net_minor'],2400)
                self.assertIsNone(all_time['previous_minor'])
                self.assertEqual(all_time['range_start'],'2024-01-14')
                for query in ['start=2024-01-01','end=2024-02-01','start=2024-03-01&end=2024-01-01',
                              'start=2024-02-30&end=2024-03-01','start=2024-01-01&end=9999-01-01',
                              'all_time=true&start=2024-01-01&end=2024-02-01',
                              'start=2024-01-01&end=2024-02-01&comparison=2023-12']:
                    self.assertEqual(client.get('/api/analytics?month=2024-03&'+query).status_code,422,query)
                client.get('/api/plaid/sandbox/preview?month=2024-03')
                with connect(database.with_suffix('.plaid-sandbox.db'),write=True) as db:
                    save_accounts(db,[{'account_id':'fixture','name':'Fixture card','type':'credit','balances':{'iso_currency_code':'USD','current':100}}],'cached')
                    save_transactions(db,[{'transaction_id':'fixture-'+str(i),'account_id':'fixture','date':day,'amount':amount,'name':'Fixture pump','iso_currency_code':'USD','pending':False} for i,(day,amount) in enumerate([('2024-01-15',10),('2024-02-29',20),('2024-03-02',90)])],[],[])
                result=client.get('/api/plaid/sandbox/preview/analytics?month=2024-03&start=2024-01-15&end=2024-03-01').json()
                self.assertEqual(result['net_minor'],3000)
                self.assertEqual(len(result['transactions']),2)

    def test_frontend_presets_cross_year_and_leap_boundaries(self):
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as output:
            subprocess.run(['node',str(root/'node_modules/typescript/bin/tsc'),str(root/'frontend/reportDates.ts'),'--target','ES2022','--module','commonjs','--skipLibCheck','--outDir',output],check=True,capture_output=True)
            script='const {reportDates}=require(process.argv[1]); console.log(JSON.stringify([reportDates("last-month","2024-03-31"),reportDates("last-quarter","2026-01-15"),reportDates("12-months","2026-01-15"),reportDates("quarter","2026-11-27")]));'
            values=json.loads(subprocess.check_output(['node','-e',script,str(Path(output)/'reportDates.js')],text=True))
            self.assertEqual(values,[{'start':'2024-02-01','end':'2024-02-29'},{'start':'2025-10-01','end':'2025-12-31'},{'start':'2025-01-16','end':'2026-01-15'},{'start':'2026-10-01','end':'2026-11-27'}])

    def test_shared_period_bounds_match_ledger_and_history_inclusively(self):
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as output:
            subprocess.run(['node',str(root/'node_modules/typescript/bin/tsc'),str(root/'frontend/reportDates.ts'),'--target','ES2022','--module','commonjs','--skipLibCheck','--outDir',output],check=True,capture_output=True)
            script='''const {reportingBounds,reportingCaption,dateInPeriod}=require(process.argv[1]);
const custom={period:'custom',start:'2024-01-15',end:'2024-03-01'};
const b=reportingBounds(custom,'2026-11','2026-11-27');
console.log(JSON.stringify({b,include:['2024-01-14','2024-01-15','2024-02-29','2024-03-01','2024-03-02'].map(d=>dateInPeriod(d,b)),leap:reportingBounds({...custom,period:'month'},'2024-02','2026-11-27'),all:reportingBounds({...custom,period:'all'},'2026-11','2026-11-27'),caption:reportingCaption({...custom,period:'all'},'2026-11','2026-11-27'),saved:custom,allIncludes:dateInPeriod('2026-11-28',reportingBounds({...custom,period:'all'},'2026-11','2026-11-27')),presets:Object.fromEntries(['last-month','quarter','last-quarter','ytd','last-year','12-months'].map(period=>[period,reportingBounds({...custom,period},'2026-11','2026-11-27')]))}));'''
            result=json.loads(subprocess.check_output(['node','-e',script,str(Path(output)/'reportDates.js')],text=True))
            self.assertEqual(result['include'],[False,True,True,True,False])
            self.assertEqual(result['b'],{'start':'2024-01-15','end':'2024-03-01'})
            self.assertEqual(result['leap'],{'start':'2024-02-01','end':'2024-02-29'})
            self.assertEqual(result['all'],{})
            self.assertTrue(result['allIncludes'])
            self.assertEqual(result['presets'],{
                'last-month':{'start':'2026-10-01','end':'2026-10-31'},
                'quarter':{'start':'2026-10-01','end':'2026-11-27'},
                'last-quarter':{'start':'2026-07-01','end':'2026-09-30'},
                'ytd':{'start':'2026-01-01','end':'2026-11-27'},
                'last-year':{'start':'2025-01-01','end':'2025-12-31'},
                '12-months':{'start':'2025-11-28','end':'2026-11-27'}})
            self.assertEqual(result['caption'],'All saved history')
            self.assertEqual(result['saved'],{'period':'custom','start':'2024-01-15','end':'2024-03-01'})
