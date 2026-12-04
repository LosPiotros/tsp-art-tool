"""Worker threads must never touch tkinter. Every background job in tsp_gui is a nested
function called `work`; inside it the only allowed `self.` attributes are the queue and the
cancel flag. Static check - runs without tkinter."""
import ast
import os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tsp_gui.py')
ALLOWED = {'q', 'cancel'}


def test_worker_threads_only_use_queue_and_cancel():
    tree = ast.parse(open(SRC, encoding='utf-8').read())
    workers = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'work']
    assert len(workers) >= 3, 'expected the cut-out, quick preview and generate workers'
    for w in workers:
        used = {n.attr for n in ast.walk(w)
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self'}
        assert used <= ALLOWED, f'worker at line {w.lineno} touches self.{sorted(used - ALLOWED)}'


def test_threads_are_started_only_with_work():
    tree = ast.parse(open(SRC, encoding='utf-8').read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'Thread':
            targets = [k.value for k in n.keywords if k.arg == 'target']
            assert targets and isinstance(targets[0], ast.Name) and targets[0].id == 'work', ast.dump(n)
