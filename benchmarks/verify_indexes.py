"""Index precheck; rebuilds only a dedicated dsc5003_a_benchmark* database.
"""
from pathlib import Path
from datetime import datetime, timedelta, timezone
import csv
import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import time

import psycopg
from sqlalchemy.engine import make_url

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'results/index-precheck'
SEED=20261117
WARMUPS=5
REPEATS=30

QUERIES={
 'availability':"""SELECT u.unit_id,u.asset_code,t.name,t.model
    FROM equipment_units u JOIN equipment_types t ON t.type_id=u.type_id
    WHERE u.status='ACTIVE' AND NOT EXISTS (
        SELECT 1 FROM reservations r WHERE r.unit_id=u.unit_id
        AND r.status IN ('RESERVED','BORROWED') AND r.start_at < %s AND r.end_at > %s)
    ORDER BY u.unit_id""",
 'student_history':"""SELECT r.reservation_id,r.start_at,r.end_at,r.status,u.asset_code,
    t.name,l.picked_up_at,l.returned_at FROM reservations r
    JOIN equipment_units u ON u.unit_id=r.unit_id
    JOIN equipment_types t ON t.type_id=u.type_id
    LEFT JOIN loans l ON l.reservation_id=r.reservation_id
    WHERE r.borrower_id=%s ORDER BY r.start_at DESC,r.reservation_id DESC LIMIT 20""",
 'monthly_counts':"""SELECT date_trunc('month',r.start_at AT TIME ZONE 'Asia/Shanghai') AS month,
    count(*) FROM reservations r WHERE r.status <> 'CANCELLED'
    AND r.start_at >= %s AND r.start_at < %s GROUP BY month ORDER BY month""",
}

def connect():
    raw=os.environ.get('DSC5003_BENCHMARK_DATABASE_URL','')
    if not raw:raise SystemExit('需要 DSC5003_BENCHMARK_DATABASE_URL。')
    url=make_url(raw)
    if url.drivername!='postgresql+psycopg' or not (url.database or '').startswith('dsc5003_a_benchmark'):
        raise SystemExit('拒绝操作：必须是 dsc5003_a_benchmark 开头的专用测试库。')
    return psycopg.connect(url.set(drivername='postgresql').render_as_string(hide_password=False),autocommit=True)


def copy_rows(db,table,columns,rows):
    with db.cursor().copy(f'COPY {table} ({columns}) FROM STDIN') as copy:
        for row in rows:copy.write_row(row)


def load_fixture(db,anchor,encoded):
    rng=random.Random(SEED)
    db.execute('DROP SCHEMA public CASCADE')
    db.execute('CREATE SCHEMA public')
    db.execute((ROOT/'database/schema.sql').read_text(encoding='utf-8'))
    # Keep both datasets identical.
    copy_rows(db,'users','user_id,name,email,password_hash,role',[
        (i,f'Bench Student {i}',f'bench.{i}@example.invalid',encoded,'STUDENT') for i in range(1,101)
    ]+[(101,'Bench Admin','bench.admin@example.invalid',encoded,'ADMIN')])
    copy_rows(db,'categories','category_id,name',[(1,'Image'),(2,'Audio')])
    copy_rows(db,'equipment_types','type_id,category_id,name,model',[
        (i,1 if i<3 else 2,f'Type {i}',f'MODEL-{i}') for i in range(1,5)])
    copy_rows(db,'equipment_units','unit_id,type_id,asset_code,location,status',[
        (i,1+(i-1)%4,f'BENCH-{i:04}',f'Room {i%5}','ACTIVE') for i in range(1,101)])
    reservations=[];loans=[]
    for idx in range(10000):
        unit=idx%100+1
        if idx<9000:
            day=idx//100
            start=anchor-timedelta(days=120-day)+timedelta(hours=9)
            status='CANCELLED' if day%3==0 else 'RETURNED'
            created=start-timedelta(days=1)
        else:
            day=(idx-9000)//100
            start=anchor+timedelta(days=day+1,hours=9 if unit%2==0 else 11)
            status='RESERVED';created=anchor
        end=start+timedelta(hours=1)
        reservations.append((idx+1,rng.randint(1,100),unit,start,end,status,created))
        if status=='RETURNED':
            loans.append((len(loans)+1,idx+1,start+timedelta(minutes=5),end-timedelta(minutes=5),101,101))
    copy_rows(db,'reservations','reservation_id,borrower_id,unit_id,start_at,end_at,status,created_at',reservations)
    copy_rows(db,'loans','loan_id,reservation_id,picked_up_at,returned_at,pickup_operator_id,return_operator_id',loans)
    # Align identity sequences after COPY.
    for table,key in [('users','user_id'),('categories','category_id'),('equipment_types','type_id'),
                      ('equipment_units','unit_id'),('reservations','reservation_id'),('loans','loan_id')]:
        db.execute(f"SELECT setval(pg_get_serial_sequence('{table}','{key}'),(SELECT max({key}) FROM {table}))")
    audit=db.execute((ROOT/'database/verify_consistency.sql').read_text(encoding='utf-8')).fetchall()
    assert all(int(count)==0 for name,count in audit),audit
    expected={'users':101,'categories':2,'equipment_types':4,'equipment_units':100,
              'reservations':len(reservations),'loans':len(loans),'maintenance_records':0}
    actual={table:db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in expected}
    assert actual==expected
    return actual


def percentile95(values):
    return sorted(values)[math.ceil(.95*len(values))-1]


def summary(values):
    return {'median_ms':statistics.median(values),'p95_ms':percentile95(values)}


def plan_indexes(node):
    result=[]
    if isinstance(node,dict):
        if 'Index Name' in node:result.append(node['Index Name'])
        for value in node.values():result+=plan_indexes(value)
    elif isinstance(node,list):
        for value in node:result+=plan_indexes(value)
    return sorted(set(result))


def signature(rows):
    encoded=json.dumps(rows,default=str,ensure_ascii=False,separators=(',',':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    raw_records=[];configurations={};fingerprints={}
    with connect() as db:
        version=db.execute('SELECT version()').fetchone()[0]
        anchor=db.execute("SELECT date_trunc('day',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'").fetchone()[0]
        params={'availability':(anchor+timedelta(days=1,hours=10,minutes=30),anchor+timedelta(days=1,hours=9,minutes=30)),
                'student_history':(17,), 'monthly_counts':(anchor-timedelta(days=120),anchor+timedelta(days=15))}
        encoded=re.search(r"'(\$argon2id\$[^']+)'",(ROOT/'database/seed_demo.sql').read_text(encoding='utf-8')).group(1)
        for config in ['baseline','candidate_indexes']:
            counts=load_fixture(db,anchor,encoded)
            if config=='candidate_indexes':
                db.execute((ROOT/'database/indexes.sql').read_text(encoding='utf-8'))
            db.execute('ANALYZE')
            measurements={}
            sizes=db.execute("SELECT indexrelname,pg_relation_size(indexrelid) FROM pg_stat_user_indexes ORDER BY indexrelname").fetchall()
            for name,query in QUERIES.items():
                for _ in range(WARMUPS):db.execute(query,params[name],prepare=False).fetchall()
                timings=[];rows=None
                for i in range(REPEATS):
                    begin=time.perf_counter_ns()
                    current=db.execute(query,params[name],prepare=False).fetchall()
                    elapsed=(time.perf_counter_ns()-begin)/1e6
                    timings.append(elapsed)
                    raw_records.append((config,name,i+1,elapsed,len(current)))
                    if rows is not None:assert current==rows
                    rows=current
                plan=db.execute('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) '+query,params[name],prepare=False).fetchone()[0]
                (OUT/f'{config}-{name}-plan.json').write_text(json.dumps(plan,default=str,indent=2)+'\n',encoding='utf-8')
                measurements[name]={**summary(timings),'rows':len(rows),'result_sha256':signature(rows),
                    'indexes_used':plan_indexes(plan),'explain_execution_ms':plan[0]['Execution Time']}
                if config=='baseline':fingerprints[name]=signature(rows)
                else:assert fingerprints[name]==signature(rows),(name,'query result changed')
            # Roll back identical 100-row trials; commit cost is excluded.
            batch=[(1+i%100,1+i%100,anchor+timedelta(days=400+i,hours=9),
                    anchor+timedelta(days=400+i,hours=10),'RESERVED',anchor) for i in range(100)]
            insert='INSERT INTO reservations(borrower_id,unit_id,start_at,end_at,status,created_at) VALUES (%s,%s,%s,%s,%s,%s)'
            write_times=[]
            for trial in range(WARMUPS+REPEATS):
                db.execute('BEGIN')
                try:
                    begin=time.perf_counter_ns()
                    with db.cursor() as cursor:cursor.executemany(insert,batch)
                    elapsed=(time.perf_counter_ns()-begin)/1e6
                finally:db.execute('ROLLBACK')
                if trial>=WARMUPS:
                    write_times.append(elapsed)
                    raw_records.append((config,'insert_100_rows_rollback',trial-WARMUPS+1,elapsed,100))
            measurements['insert_100_rows_rollback']=summary(write_times)
            configurations[config]={'counts':counts,'index_bytes_before_write':dict(sizes),'measurements':measurements}
            print(config,json.dumps(measurements),flush=True)
    with (OUT/'raw-timings.csv').open('w',newline='',encoding='utf-8') as out:
        writer=csv.writer(out);writer.writerow(['configuration','metric','iteration','duration_ms','rows']);writer.writerows(raw_records)
    report={'scope':'A independent index precheck, not D final scale evaluation','seed':SEED,
        'anchor_utc':anchor.isoformat(),'postgres':version,'python':platform.python_version(),
        'platform':platform.platform(),'cpu_logical_count':os.cpu_count(),
        'warmups':WARMUPS,'repeats':REPEATS,'p95_method':'nearest rank, ceil(0.95*N)',
        'timing':'psycopg execute+fetch round trip milliseconds; no HTTP; warm cache; prepare=False',
        'write_timing':'100 inserts; excludes BEGIN, COMMIT/ROLLBACK; each batch is rolled back',
        'queries':QUERIES,'params':{key:list(value) for key,value in params.items()},
        'configurations':configurations,'query_results_equal':True,
        'limitations':['one synthetic dataset','one parameter set per query','warm cache only',
                       'not a hardware-isolated benchmark','D joint decision and three-scale experiment pending']}
    (OUT/'summary.json').write_text(json.dumps(report,default=str,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Index precheck finished; raw samples and six plans saved.')


if __name__=='__main__':main()
