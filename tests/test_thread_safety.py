"""Worker threads must never touch tkinter. Every background job in the window (tsp_gui and its
gui/ parts) is a nested
function called `work`; inside it the only allowed `self.` attributes are the queue and the
cancel flag. Static check - runs without tkinter."""
import ast
import glob
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = [os.path.join(HERE, 'tsp_gui.py')] + sorted(glob.glob(os.path.join(HERE, 'gui', '*.py')))


def trees():
    return [ast.parse(open(f, encoding='utf-8').read()) for f in SOURCES]
ALLOWED = {'q', 'cancel'}


def test_worker_threads_only_use_queue_and_cancel():
    assert len(SOURCES) >= 6
    workers = [n for t in trees() for n in ast.walk(t) if isinstance(n, ast.FunctionDef) and n.name == 'work']
    assert len(workers) >= 3, 'expected the cut-out, quick preview and generate workers'
    for w in workers:
        used = {n.attr for n in ast.walk(w)
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self'}
        assert used <= ALLOWED, f'worker at line {w.lineno} touches self.{sorted(used - ALLOWED)}'


def test_threads_are_started_only_with_work():
    for n in (n for t in trees() for n in ast.walk(t)):
        if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'Thread':
            targets = [k.value for k in n.keywords if k.arg == 'target']
            assert targets and isinstance(targets[0], ast.Name) and targets[0].id == 'work', ast.dump(n)
