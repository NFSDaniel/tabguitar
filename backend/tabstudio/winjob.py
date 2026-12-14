"""Windows Job Object wrapper for killing a process tree including grandchildren.

This module is only imported on Windows (guarded by sys.platform == "win32").
It uses ctypes to create a Job Object with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
so that closing the job handle terminates every process in the tree.
"""

from __future__ import annotations

import contextlib
import ctypes
import sys
from ctypes import wintypes
from typing import Self

if sys.platform != "win32":
    raise ImportError("winjob is only available on Windows")

# Windows API constants
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

# Load kernel32
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Function prototypes
CreateJobObjectW = kernel32.CreateJobObjectW
CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
CreateJobObjectW.restype = wintypes.HANDLE

SetInformationJobObject = kernel32.SetInformationJobObject
SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
]
SetInformationJobObject.restype = wintypes.BOOL

AssignProcessToJobObject = kernel32.AssignProcessToJobObject
AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
AssignProcessToJobObject.restype = wintypes.BOOL

CloseHandle = kernel32.CloseHandle
CloseHandle.argtypes = [wintypes.HANDLE]
CloseHandle.restype = wintypes.BOOL

OpenProcess = kernel32.OpenProcess
OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
OpenProcess.restype = wintypes.HANDLE

PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001


# JOBOBJECT_EXTENDED_LIMIT_INFORMATION structure
class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", wintypes.ULONGLONG),
        ("WriteOperationCount", wintypes.ULONGLONG),
        ("OtherOperationCount", wintypes.ULONGLONG),
        ("ReadTransferCount", wintypes.ULONGLONG),
        ("WriteTransferCount", wintypes.ULONGLONG),
        ("OtherTransferCount", wintypes.ULONGLONG),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class WinJob:
    """A Windows Job Object that kills its process tree when closed.

    The handle is closed explicitly via ``close()`` or a context manager.
    ``__del__`` is intentionally omitted to avoid finalizer foot-guns.
    """

    def __init__(self) -> None:
        self._handle: wintypes.HANDLE | None = None
        self._create_job()

    def _create_job(self) -> None:
        handle = CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = handle

        # Configure: KILL_ON_JOB_CLOSE only (no BREAKAWAY_OK — we want the guarantee).
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        result = SetInformationJobObject(
            self._handle,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not result:
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())

    def assign_process(self, pid: int) -> bool:
        """Assign a process to this job. Returns False if the process is already gone."""
        if self._handle is None:
            return False
        proc_handle = OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not proc_handle:
            return False
        try:
            result = AssignProcessToJobObject(self._handle, proc_handle)
            return bool(result)
        finally:
            CloseHandle(proc_handle)

    def close(self) -> None:
        """Close the job handle, which kills all assigned processes."""
        if self._handle is not None:
            with contextlib.suppress(OSError):
                CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
