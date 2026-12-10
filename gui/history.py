"""history.py - undo / redo of the window's state (settings, picture edits, cut-out).

A state is any value that compares with ==; the window builds it from its form fields, the
picture preparation and the cut-out mask. Each step has a short label for the history panel.
Nothing here touches tkinter."""


class History:
    """Undo stack of states. record() adds a state when it differs from the current one;
    undo() / redo() / jump() return the state to restore, or None when there is nothing to do."""

    def __init__(self, state, limit=100, label='Start'):
        self.limit = limit
        self.reset(state, label)

    def reset(self, state, label='Start'):
        self.done = [state]       # done[-1] is the current state
        self.undone = []          # undone[-1] is the next redo
        self.done_labels = [label]
        self.undone_labels = []

    def record(self, state, label='Change'):
        if state == self.done[-1]:
            return False
        self.done.append(state)
        self.done_labels.append(label)
        del self.done[:-self.limit]
        del self.done_labels[:-self.limit]
        self.undone.clear()
        self.undone_labels.clear()
        return True

    def undo(self):
        if len(self.done) < 2:
            return None
        self.undone.append(self.done.pop())
        self.undone_labels.append(self.done_labels.pop())
        return self.done[-1]

    def redo(self):
        if not self.undone:
            return None
        self.done.append(self.undone.pop())
        self.done_labels.append(self.undone_labels.pop())
        return self.done[-1]

    def can_undo(self):
        return len(self.done) > 1

    def can_redo(self):
        return bool(self.undone)

    def timeline(self):
        """[(label, is_current)] from the oldest step to the newest redo step."""
        labels = self.done_labels + self.undone_labels[::-1]
        cur = len(self.done) - 1
        return [(lab, i == cur) for i, lab in enumerate(labels)]

    def jump(self, index):
        """Go to step `index` of timeline() (several undos or redos at once)."""
        states = self.done + self.undone[::-1]
        labels = self.done_labels + self.undone_labels[::-1]
        if not 0 <= index < len(states) or index == len(self.done) - 1:
            return None
        self.done, self.undone = states[:index + 1], states[index + 1:][::-1]
        self.done_labels, self.undone_labels = labels[:index + 1], labels[index + 1:][::-1]
        return self.done[-1]


class Ref:
    """Wraps an object (such as a numpy mask) so that states compare it by identity:
    a new mask is a change, the same mask object is not."""

    def __init__(self, obj):
        self.obj = obj

    def __eq__(self, other):
        return isinstance(other, Ref) and other.obj is self.obj

    __hash__ = None


def describe_change(old, new, names=None):
    """Short label for what changed between two window states ({'v', 'prep', 'mask'})."""
    names = names or {}
    parts = []
    for k, v in new['v'].items():
        if old['v'].get(k) != v:
            parts.append(f'{names.get(k, k)} = {v}')
    po, pn = old['prep'], new['prep']
    if len(pn.get('strokes', [])) != len(po.get('strokes', [])):
        d = len(pn.get('strokes', [])) - len(po.get('strokes', []))
        if d > 0:
            parts.append(f'{pn["strokes"][-1][0]} brush stroke')
        else:
            parts.append('strokes cleared' if not pn.get('strokes') else 'stroke removed')
    for k, word in (('crop', 'crop'), ('box', 'subject box'), ('rotate', 'turn'), ('flip', 'mirror'),
                    ('cutout', 'use cut-out'), ('soft', 'soft edge'), ('brightness', 'brightness'),
                    ('contrast', 'contrast'), ('face_detail', 'face-aware detail')):
        if po.get(k) != pn.get(k):
            parts.append(word)
    if old.get('mask') != new.get('mask'):
        parts.append('cut-out')
    if not parts:
        return 'Change'
    text = ', '.join(parts[:3]) + (f' (+{len(parts) - 3})' if len(parts) > 3 else '')
    return text if len(text) <= 60 else text[:57] + '...'
