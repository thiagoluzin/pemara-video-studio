"""Owned subprocess whose cancellation also ends its Windows child processes."""
import os
import subprocess


class TreeProcess(subprocess.Popen):
    def terminate(self):
        if os.name=='nt' and self.poll() is None:
            result=subprocess.run(['taskkill','/PID',str(self.pid),'/T','/F'],capture_output=True,
                                  timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode==0:return
        if self.poll() is None:super().terminate()

    def kill(self):
        self.terminate()
