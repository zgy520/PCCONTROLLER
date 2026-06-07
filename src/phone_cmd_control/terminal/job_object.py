import ctypes
from ctypes import wintypes
import os
from phone_cmd_control.logging_setup import logger

# Windows Constants
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectExtendedLimitInformation = 9

class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_void_p),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]

class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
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

class WindowsJobObject:
    def __init__(self, name: str = None):
        self.handle = None
        if os.name != "nt":
            logger.info("Not running on Windows. Job Object is disabled.")
            return

        # Create Job Object
        self.handle = ctypes.windll.kernel32.CreateJobObjectW(None, name)
        if not self.handle:
            err = ctypes.GetLastError()
            logger.error(f"Failed to create Job Object. Error: {err}")
            raise ctypes.WinError(err)

        # Configure Limit Information to kill processes when job handles are closed
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

        res = ctypes.windll.kernel32.SetInformationJobObject(
            self.handle,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info)
        )
        if not res:
            err = ctypes.GetLastError()
            logger.error(f"Failed to set Job Object Limit Information. Error: {err}")
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None
            raise ctypes.WinError(err)
            
        logger.info("Successfully created and configured Windows Job Object.")

    def assign_process(self, pid: int) -> bool:
        if not self.handle:
            return False

        # Open process handle
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_TERMINATE = 0x0001
        h_process = ctypes.windll.kernel32.OpenProcess(
            PROCESS_SET_QUOTA | PROCESS_TERMINATE,
            False,
            pid
        )
        if not h_process:
            err = ctypes.GetLastError()
            logger.error(f"Failed to OpenProcess {pid} for Job assignment. Error: {err}")
            return False

        try:
            res = ctypes.windll.kernel32.AssignProcessToJobObject(self.handle, h_process)
            if not res:
                err = ctypes.GetLastError()
                logger.error(f"Failed to AssignProcessToJobObject. Error: {err}")
                return False
            logger.info(f"Assigned process PID {pid} to Job Object.")
            return True
        finally:
            ctypes.windll.kernel32.CloseHandle(h_process)

    def close(self):
        if self.handle:
            # Closing the job handle terminates all processes inside it due to JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None
            logger.info("Job Object handle closed. All associated processes should be terminated.")
