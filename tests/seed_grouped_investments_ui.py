"""Disposable multi-account investment fixture; no provider access."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tests import check_frontend_refresh_ui as preview
from finance.db import connect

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

if __name__=='__main__':
    preview.seed=seed
    with TemporaryDirectory(prefix='grouped-investments-',dir=ROOT/'data') as folder:
        preview.serve(preview.free_port(),folder)
