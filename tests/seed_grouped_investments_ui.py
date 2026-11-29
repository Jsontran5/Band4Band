"""Disposable multi-account investment fixture; no provider access."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tests import check_frontend_refresh_ui as preview
from finance.db import connect
from finance.investments import save_activity
from datetime import date,datetime,timedelta,timezone

base_seed=preview.seed

def seed(database):
    base_seed(database)
    with connect(database.with_suffix('.plaid-live.db'),write=True) as db:
        original=dict(db.execute("SELECT * FROM accounts WHERE type='investment' LIMIT 1").fetchone())
        template=dict(db.execute('SELECT * FROM investment_holdings LIMIT 1').fetchone())
        for identifier,name,balance,subtype in [('qa-roth','Robinhood Roth IRA with a long synthetic account display name',200000,'roth'),('qa-crypto','Robinhood Crypto',200000,'crypto exchange'),('qa-empty','Investment account awaiting holdings',0,'brokerage')]:
            account={**original,'id':identifier,'name':name,'current_minor':balance,'subtype':subtype}
            columns=','.join(account)
            db.execute('INSERT INTO accounts('+columns+') VALUES ('+','.join('?' for _ in account)+')',tuple(account.values()))
        for identifier,security_id,name,value,basis,units,kind in [
            ('qa-roth','qa-roth-fund','Retirement diversified fund',2000,1800,10,'etf'),
            ('qa-crypto','qa-bitcoin','Bitcoin',1500,1000,'0.025','cryptocurrency'),
            ('qa-crypto','qa-ether','Ethereum without supplied basis',500,None,'0.125','cryptocurrency')]:
            payload={**json.loads(template['payload']),'account_id':identifier,'security_id':security_id,'institution_value':value,'cost_basis':basis,'quantity':units,'institution_price':value/float(units)}
            security={'security_id':security_id,'name':name,'ticker_symbol':security_id.upper(),'type':kind,'is_cash_equivalent':kind=='cryptocurrency'}
            db.execute('INSERT INTO investment_holdings(account_id,security_id,payload,security,retrieved_at) VALUES (?,?,?,?,?)',(identifier,security_id,json.dumps(payload),json.dumps(security),template['retrieved_at']))
        today=date.today()
        activity=[]
        for index in range(29):
            kind='buy' if index%2==0 else 'sell'
            row={'investment_transaction_id':'holding-history-'+str(index),'account_id':'qa-crypto','security_id':'qa-bitcoin','date':(today-timedelta(days=index)).isoformat(),'name':'Synthetic Bitcoin '+kind,'type':kind,'subtype':kind,'amount':100 if kind=='buy' else -120,'quantity':'0.0025','price':40000 if kind=='buy' else 48000,'fees':0,'iso_currency_code':'USD'}
            activity.append((row,{'security_id':'qa-bitcoin','name':'Bitcoin','ticker_symbol':'QA-BITCOIN','type':'cryptocurrency'}))
        old={**activity[0][0],'investment_transaction_id':'holding-history-old','date':today.replace(year=today.year-1,month=1,day=15).isoformat()}
        activity.append((old,activity[0][1]))
        for index,(kind,subtype,amount,currency) in enumerate([
            ('cash','deposit',-1500,'USD'),('cash','withdrawal',200,'USD'),
            ('cash','dividend',-25,'USD'),('cash','qualified dividend',2,'USD'),
            ('cash','interest',-6.5,'USD'),('buy','dividend reinvestment',25,'USD'),
            ('transfer','transfer',-700,'USD'),('cash','management fee',3,'USD'),
            ('cash','deposit',-100,'EUR'),('cash','interest',None,'EUR')]):
            activity.append(({'investment_transaction_id':'cash-flow-'+str(index),'account_id':'qa-roth',
                'date':today.isoformat(),'type':kind,'subtype':subtype,'name':'Synthetic '+subtype,
                'amount':amount,'iso_currency_code':currency,'quantity':0,'fees':0},{}))
        activity.extend([
            ({'investment_transaction_id':'cash-funding','account_id':'qa-roth','date':today.isoformat(),
              'type':'transfer','subtype':'transfer','name':'Debit card funding of 10.44 into Synthetic Brokerage account - TRANSFER',
              'amount':-10.44,'iso_currency_code':'USD'},{}),
            ({'investment_transaction_id':'internal-out','account_id':'qa-roth','date':today.isoformat(),
              'type':'transfer','subtype':'transfer','name':'Cash transfer to Robinhood Crypto',
              'quantity':0,'amount':500,'iso_currency_code':'USD'},{}),
            ({'investment_transaction_id':'internal-in','account_id':'qa-crypto','date':today.isoformat(),
              'type':'cash','subtype':'deposit','name':'Cash deposit from retirement account',
              'amount':-500,'iso_currency_code':'USD'},{}),
        ])
        save_activity(db,activity,old['date'],today.isoformat(),datetime.now(timezone.utc).isoformat(),scope=['qa-crypto','qa-roth'])


if __name__=='__main__':
    preview.seed=seed
    with TemporaryDirectory(prefix='grouped-investments-',dir=ROOT/'data') as folder:
        preview.serve(preview.free_port(),folder)
