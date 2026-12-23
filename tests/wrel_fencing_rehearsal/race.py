"""TP-LC-11. Two fresh processes, distinct locks, one file and a start barrier."""
import multiprocessing as mp
import sqlite3
from contextlib import closing
from dataclasses import replace
from fixture import *
from contract import call,claim,snap
from hashlib import sha256

def contestant(path,number,barrier,pipe):
    with BusyCounter() as busy, patch.dict(os.environ,env(path),clear=True),closing(kbc.connect(path)) as conn:
        lock='fixture:'+str(number)
        while True:
            tid=pipe.recv()
            if tid is None:
                pipe.send(len(busy.errors))
                break
            barrier.wait(15)
            held=claim(conn,tid,lock)
            pipe.send(held.current_run_id if held else None)
            action=pipe.recv()
            if action=='loser':
                # Even knowing the current run number must not substitute for its lock.
                invalid=replace(kb.get_task(conn,tid),claim_lock=lock)
                answers=[call(op,invalid) for op in ('comment','heartbeat','auto','block','request_review','complete')]
                pipe.send(answers)
            else:
                pipe.send(held is not None)

def main():
    ctx=mp.get_context('spawn')
    barrier=ctx.Barrier(2)
    winners=[0,0]
    records=[]
    with board() as (path,conn),closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as observer:
        ends=[ctx.Pipe() for _ in range(2)]
        procs=[ctx.Process(target=contestant,args=(path,i,barrier,end)) for i,(_,end) in enumerate(ends)]
        def receive(pipe):
            assert pipe.poll(25),'contestant timeout'
            return pipe.recv()
        for p in procs:
            p.start()
        try:
            for n in range(100):
                tid=make(conn)
                for pipe,_ in ends:
                    pipe.send(tid)
                ids=[receive(pipe) for pipe,_ in ends]
                assert ids.count(None)==1,ids
                winner=1-ids.index(None)
                winners[winner]+=1
                current=kb.get_task(conn,tid)
                assert current.current_run_id==ids[winner] and current.claim_lock=='fixture:'+str(winner)
                assert observer.execute("SELECT count(*) FROM task_runs WHERE task_id=?",(tid,)).fetchone()==(1,)
                before=snap(path)
                for i,(pipe,_) in enumerate(ends):
                    pipe.send('winner' if i==winner else 'loser')
                results=[receive(pipe) for pipe,_ in ends]
                assert results[winner] is True and results[1-winner]==[False]*6
                after=snap(path)
                assert before==after
                assert call('complete',current)
                assert observer.execute('SELECT status FROM tasks WHERE id=?',(tid,)).fetchone()==('done',)
                records.append(dict(round=n+1,winner=winner,run=ids[winner],
                                    before=sha256(repr(before).encode()).hexdigest(),
                                    after=sha256(repr(after).encode()).hexdigest(),late_writes_rejected=6))
            for pipe,_ in ends:
                pipe.send(None)
            busy_counts=[receive(pipe) for pipe,_ in ends]
            assert busy_counts==[0,0],busy_counts
            for p in procs:
                p.join(15)
                assert p.exitcode==0
        finally:
            for p in procs:
                if p.is_alive():
                    p.terminate()
                    p.join(5)
            for pair in ends:
                for end in pair:
                    end.close()
    print(json.dumps(dict(rounds=len(records),winners=winners,losing_mutations=0,sqlite_busy_or_locked=busy_counts,
                          refused=sum(r['late_writes_rejected'] for r in records),results=records),indent=2))

if __name__=='__main__':
    main()
