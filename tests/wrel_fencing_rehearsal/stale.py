"""Old worker remains alive across native reclaim. Clock changes affect only the test processes."""
import multiprocessing as mp
from contextlib import closing
from hashlib import sha256
from contract import *


def old_worker(path, pipe):
    with BusyCounter() as busy, patch.dict(os.environ, env(path), clear=True):
        with closing(kbc.connect(path)) as conn:
            old=kb.get_task(conn,pipe.recv())
            with worker(old):
                pipe.send((old.current_run_id,invoke('comment',old.id).get('ok')))
                now=pipe.recv()
                with patch('time.time',return_value=now):
                    for op in OPS:
                        if pipe.recv()!=op:
                            raise RuntimeError('unexpected step')
                        if op=='auto':
                            tools._auto_heartbeat_last_attempt=0
                            pipe.send(dict(ok=tools.heartbeat_current_worker_from_env()))
                        else:
                            pipe.send(invoke(op,old.id))
                    pipe.send(len(busy.errors))


def fingerprint(path):
    return sha256(repr(snap(path)).encode()).hexdigest()


def main():
    ctx=mp.get_context('spawn')
    pipe,other=ctx.Pipe()
    def receive():
        if not pipe.poll(20):
            raise TimeoutError("worker response missing")
        return pipe.recv()
    with board() as (path,conn):
        tid=make(conn)
        original=claim(conn,tid)
        child=ctx.Process(target=old_worker,args=(path,other))
        child.start()
        try:
            pipe.send(tid)
            assert receive()==(original.current_run_id,True)
            now=original.claim_expires+1
            with patch('time.time',return_value=now):
                assert kb.release_stale_claims(conn,signal_fn=forbidden)==1
                new=claim(conn,tid)
                assert new.current_run_id!=original.current_run_id
                assert new.claim_lock==original.claim_lock
                pipe.send(now)
                results=[]
                for op in OPS:
                    before=fingerprint(path)
                    pipe.send(op)
                    reply=receive()
                    after=fingerprint(path)
                    assert not reply.get('ok') and before==after,(op,reply)
                    if op!='auto':
                        assert 'STALE_OR_EXPIRED' in reply['error'] or (
                            op=='heartbeat' and 'could not heartbeat' in reply['error']),reply
                    results.append(dict(op=op,refused=True,before=before,after=after))
                busy=receive()
                assert busy==0
                assert call('complete',new)
            child.join(10)
            assert child.exitcode==0
            print(json.dumps(dict(test='TP-LC-10',old=original.current_run_id,current=new.current_run_id,
                old_precheck=True,successor_completed=True,refused=len(results),sqlite_busy_or_locked=busy,results=results),indent=2))
        finally:
            if child.is_alive():
                child.terminate()
                child.join(5)
            pipe.close()
            other.close()


if __name__=='__main__':
    main()
