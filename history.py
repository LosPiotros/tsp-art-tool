"""history.py - undo / redo of the window's state (settings, picture edits, cut-out).

A state is any value that compares with ==; the window builds it from its form fields, the
picture preparation and the cut-out mask. Nothing here touches tkinter."""


class History:
    """Undo stack of states. record() adds a state when it differs from the current one;
    undo() / redo() return the state to restore, or None when there is nothing to do."""

    def __init__(self, state, limit=100):
        self.limit = limit
        self.reset(state)

    def reset(self, state):
        self.done = [state]       # done[-1] is the current state
        self.undone = []

    def record(self, state):
        if state == self.done[-1]:
            return False
        self.done.append(state)
        del self.done[:-self.limit]
        self.undone.clear()
        return True

    def undo(self):
        if len(self.done) < 2:
            return None
        self.undone.append(self.done.pop())
        return self.done[-1]

    def redo(self):
        if not self.undone:
            return None
        self.done.append(self.undone.pop())
        return self.done[-1]

    def can_undo(self):
        return len(self.done) > 1

    def can_redo(self):
        return bool(self.undone)


class Ref:
    """Wraps an object (such as a numpy mask) so that states compare it by identity:
    a new mask is a change, the same mask object is not."""

    def __init__(self, obj):
        self.obj = obj

    def __eq__(self, other):
        return isinstance(other, Ref) and other.obj is self.obj

    __hash__ = None
