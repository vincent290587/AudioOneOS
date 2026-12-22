"""Load the board's daemons (scripts without .py) as modules, on the PC."""
import importlib.machinery
import importlib.util
import os
import sys

TOP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
USER = os.path.join(TOP, "project-spec/meta-user/recipes-user")
sys.dont_write_bytecode = True


def path(name, f=None):
    return os.path.join(USER, name, "files", f or name)


def load(name):
    loader = importlib.machinery.SourceFileLoader(name + "_under_test", path(name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


class Clock:
    """A settable replacement for the `time` module's clocks."""

    def __init__(self, real, t=1000.0):
        self.real, self.t = real, t

    def __getattr__(self, k):
        return getattr(self.real, k)

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s
