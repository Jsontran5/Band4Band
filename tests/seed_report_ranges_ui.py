"""Disposable date-range browser fixture; provider access is disabled."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from datetime import date,timedelta

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from finance.api import create_app
from finance.db import connect
from finance.plaid_sandbox import save_transactions
from tests import check_frontend_refresh_ui as preview

base_seed=preview.seed


def seed(database):
    base_seed(database)
    with connect(database.with_suffix('.plaid-live.db'),write=True) as db:
        account=db.execute("SELECT id FROM accounts WHERE type='credit' LIMIT 1").fetchone()[0]
        tomorrow=(date.today()+timedelta(days=1)).isoformat()
        save_transactions(db,[{'transaction_id':'ahead-dated-fixture','account_id':account,
            'date':tomorrow,'amount':38,'name':'Ahead dated bank purchase',
            'iso_currency_code':'USD','pending':False}],[],[])
    with TestClient(create_app(database),base_url='http://127.0.0.1',headers={'x-finance-request':'1'}) as client:
        account=client.post('/api/accounts',json={'name':'Range fixture historical checking','kind':'checking','opening_balance_minor':100000,'date':'2024-01-01'}).json()['id']
        category=client.post('/api/categories',json={'name':'Range test gas','kind':'expense'}).json()['id']
        for day,amount,kind in [('2024-01-14',900,'expense'),('2024-01-15',1000,'expense'),('2024-02-29',2000,'expense'),('2024-02-29',500,'refund'),('2024-03-01',3000,'expense'),('2024-03-02',9000,'expense')]:
            response=client.post('/api/transactions',json={'account_id':account,'category_id':category,'kind':kind,'date':day,'amount_minor':amount,'merchant':'Range fixture '+day+' '+kind})
            assert response.status_code==201,response.text


if __name__=='__main__':
    preview.seed=seed
    with TemporaryDirectory(prefix='range-preview-',dir=ROOT/'data') as folder:
        preview.serve(preview.free_port(),folder)
