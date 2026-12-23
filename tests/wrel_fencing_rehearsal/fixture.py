"""Disposable Linux integration harness. No imports from an installed gateway."""
import json,os,sys,tempfile,types
from pathlib import Path
from contextlib import contextmanager,nullcontext
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'native'
sys.path[:0]=[str(SRC),str(ROOT/'candidate'),str(ROOT/'shadow')]
def standin(name, **symbols):
    mod=types.ModuleType(name)
    vars(mod).update(symbols)
    sys.modules[name]=mod

def forbidden(*args,**kwargs):
    raise AssertionError("unrelated service requested")

class Registry:
    def __init__(self):
        self.schemas={}
    def register(self,**kw):
        self.schemas[kw['name']]=kw['schema']
    def get_schema(self,name):
        return self.schemas[name]

for name in ('tools','hermes_cli','agent','utils'):
    standin(name,__path__=[str(SRC/name)])
sys.modules['utils'].unlink_files_older_than=forbidden
standin("utils.git",run_git=forbidden)
standin("hermes_cli.worktree_ops",release_lsp_clients=forbidden)
standin("tools.toolsets",get_toolset_names=lambda:['kanban'])
standin("tools.registry",registry=Registry(),no_cache_check_fn=lambda f:f,tool_error=lambda s:json.dumps({'error':s}))
standin("hermes_cli.goals",judge_goal=forbidden)
standin("hermes_cli.config",cfg_get=lambda *a,**k:None,load_config=lambda:{})
standin("hermes_cli.profiles",normalize_profile_name=str.lower,profile_exists=lambda name:name in {'builder','critic'},
        list_profile_names=lambda:['builder','critic'],current_profile_name=lambda *a:'builder',
        get_active_profile_name=lambda:'builder')
standin("agent.redact",redact_sensitive_text=lambda value,**kw:value)
standin("hermes_cli.lifecycle",has_hook=lambda *a:False,invoke_hook=forbidden)
from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from hermes_cli import kanban_db_dispatch as dispatch
from tools import kanban_tools as tools

@contextmanager
def board():
    with tempfile.TemporaryDirectory(prefix='wrel-native-') as temp:
        path=Path(temp).resolve()/'kanban.db'
        with patch.dict(os.environ,env(path),clear=True):
            conn=kbc.connect(path)
            try:
                yield path,conn
            finally:
                conn.close()

def env(path):
    return dict({k:os.environ[k] for k in ('PATH','SystemRoot','WINDIR','TEMP','TMP') if k in os.environ},
                HERMES_HOME=str(path.parent),HOME=str(path.parent),USERPROFILE=str(path.parent),
                HERMES_KANBAN_DB=str(path),HERMES_KANBAN_BOARD='default',HERMES_PROFILE='builder')

def make(conn):
    return kb.create_task(conn,title='Fixture',assignee='builder',workspace_kind='scratch')

def worker(task):
    return patch.dict(os.environ,dict(HERMES_KANBAN_TASK=task.id,HERMES_KANBAN_RUN_ID=str(task.current_run_id),
                                        HERMES_KANBAN_CLAIM_LOCK=task.claim_lock))

def invoke(op,tid):
    args={'complete':{'summary':'fixture'},'block':{'reason':'hold'},'request_review':{'summary':'fixture','reviewer':'critic'},
          'heartbeat':{'note':'alive'},'comment':{'body':'fixture'},'schedule':{'reason':'deferred'}}[op]
    return json.loads(getattr(tools,'_handle_'+op)(dict(args,task_id=tid)))

class BusyCounter:
    """Count SQLite busy or locked errors including retries caught below the handler."""
    def __init__(self):
        self.errors=set()
    def trace(self,frame,event,arg):
        if event=='exception':
            ex=arg[1]
            if getattr(ex,'sqlite_errorcode',0) and ex.sqlite_errorcode & 255 in (5,6):
                self.errors.add(ex)
        return self.trace
    def __enter__(self):
        self.previous=sys.gettrace()
        sys.settrace(self.trace)
        return self
    def __exit__(self,*args):
        sys.settrace(self.previous)
