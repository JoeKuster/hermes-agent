"""Run against the pinned board modules with a single disposable home per case."""
from fixture import *
import time,sqlite3
from contextlib import closing

OPS=('complete','block','request_review','comment','heartbeat','auto','schedule')
def snap(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        return tuple(db.iterdump())

def call(op,task):
    with worker(task):
        if op=='auto':
            tools._auto_heartbeat_last_attempt=0
            return tools.heartbeat_current_worker_from_env()
        return invoke(op,task.id).get('ok') is True

def claim(conn,tid,lock='fixture:1'):
    return kb.claim_task(conn,tid,claimer=lock,ttl_seconds=300,expect_assignee='builder')

def exercise(op,case):
    with board() as (path,conn):
        tid=make(conn)
        with patch('time.time',return_value=1800000000):
            old=claim(conn,tid)
        now=old.claim_expires+{'valid':-120,'boundary':0,'expired':1,'superseded':2}[case]
        with patch('time.time',return_value=now):
            if case=='superseded':
                assert kb.release_stale_claims(conn,signal_fn=forbidden)==1
                new=claim(conn,tid)
                assert new and new.current_run_id!=old.current_run_id
            before=snap(path)
            ok=call(op,old)
            changed=before!=snap(path)
            if case=='superseded' and not changed:
                assert call('comment',new)
            return {'accepted':ok,'changed':changed}

def matrix():
    return {case:{op:exercise(op,case) for op in OPS}
            for case in ('valid','boundary','expired','superseded')}

if __name__=='__main__':
    print(json.dumps(matrix(),indent=2))
