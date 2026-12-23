"""Run pinned source in a disposable copy, not the installed service or its database."""
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def require(condition, reason):
    if not condition:
        raise SystemExit('HOLD: ' + reason)


def main():
    require(__debug__, 'assertions must be enabled')
    pins = json.loads((HERE / 'pins.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(prefix='wrel-split-fence-') as tmp:
        root = Path(tmp).resolve()
        for name, digest in pins.items():
            source = (REPO / name).resolve()
            require(source.is_relative_to(REPO) and source.is_file(), 'missing or invalid source ' + name)
            raw = source.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == digest, 'source drift ' + name)
            target = root / 'native' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        checks = root / 'checks'
        checks.mkdir()
        for name in ('fixture.py', 'contract.py', 'race.py', 'stale.py'):
            shutil.copyfile(HERE / name, checks / name)
        env = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'WINDIR') if k in os.environ}
        env.update(HOME=str(root), USERPROFILE=str(root), HERMES_HOME=str(root/'home'), TEMP=str(root), TMP=str(root), TMPDIR=str(root))

        def run(name):
            proc = subprocess.run([sys.executable, '-E', '-s', '-B', str(checks / (name + '.py'))],
                                  cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=180)
            require(proc.returncode == 0, name + ' failed: ' + proc.stderr[-500:])
            return json.loads(proc.stdout)

        matrix, stale, race = run('contract'), run('stale'), run('race')
        require(set(matrix) == {'valid', 'boundary', 'expired', 'superseded'}, 'missing cases')
        for group, row in matrix.items():
            require(set(row) == {'complete', 'block', 'request_review', 'comment', 'heartbeat', 'auto', 'schedule'}, 'missing operation')
            require(all(item['accepted'] == item['changed'] == (group == 'valid') for item in row.values()), 'invalid transition ' + group)
        require(stale['refused'] == 7 and stale['successor_completed'] and stale['sqlite_busy_or_locked'] == 0, 'stale process rejection')
        require(race['rounds'] == sum(race['winners']) == 100 and race['refused'] == 600 and not any(race['sqlite_busy_or_locked']) and race['losing_mutations'] == 0, 'claim contention')
        require(all(hashlib.sha256((root/'native'/name).read_bytes()).hexdigest() == digest for name,digest in pins.items()), 'source mutation')
        print(json.dumps({'result':'PASS', 'activation':'OFF', 'system':platform.system(), 'python':platform.python_version(), 'sqlite':sqlite3.sqlite_version, 'source_pins':len(pins), 'valid_operations':7,'stale_operations_unchanged':21,'old_process_refusals':7,'successor_completed':True,'races':100,'loser_writes_rejected':600,'sqlite_busy_or_locked':0},indent=2))

if __name__ == '__main__':
    main()
