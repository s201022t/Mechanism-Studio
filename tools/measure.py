"""Run a command and record wall time, CPU time and peak memory of the whole process tree.

    python tools/measure.py out/perf/name.json -- <command> [args...]

Windows only (a job object counts every child, the pool workers included). The
memory figure is the peak of committed memory of all processes together, not the
working set.
"""
import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path


class _Accounting(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_longlong), ("TotalKernelTime", ctypes.c_longlong),
                ("ThisPeriodTotalUserTime", ctypes.c_longlong), ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]


class _Limits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
                # IO_COUNTERS
                ("Io", ctypes.c_ulonglong * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def measure(command: list[str], **popen) -> dict:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                 wintypes.DWORD, ctypes.c_void_p]
    job = kernel.CreateJobObjectW(None, None)
    started = time.perf_counter()
    child = subprocess.Popen(command, **popen)
    if not kernel.AssignProcessToJobObject(job, wintypes.HANDLE(int(child._handle))):
        child.kill()
        raise ctypes.WinError(ctypes.get_last_error())
    code = child.wait()
    wall = time.perf_counter() - started
    used, limits = _Accounting(), _Limits()
    for kind, target in ((1, used), (9, limits)):
        if not kernel.QueryInformationJobObject(job, kind, ctypes.byref(target), ctypes.sizeof(target), None):
            raise ctypes.WinError(ctypes.get_last_error())
    cpu = (used.TotalUserTime + used.TotalKernelTime) / 1e7
    return {"command": command, "exit_code": code, "wall_s": round(wall, 1), "cpu_s": round(cpu, 1),
            "peak_commit_mb": round(limits.PeakJobMemoryUsed / 2 ** 20), "processes": used.TotalProcesses}


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] != "--":
        print(__doc__)
        return 2
    result = measure(argv[2:])
    target = Path(argv[0])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
