"""A tiny job registry that remembers each job's process id."""
import subprocess


class Jobs:
    def __init__(self):
        self.pids = {}

    def register(self, name, pid):
        """Remember the process id of a running job."""
        self.pids[name] = pid

    def stop(self, name):
        """Stop the named job with a TERM signal and forget it.

        Returns True when a job was signaled, False when the name is unknown.
        """
        raise NotImplementedError
