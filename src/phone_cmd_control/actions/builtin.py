import subprocess
import os
import ctypes
from phone_cmd_control.logging_setup import logger, log_audit

def lock_workstation() -> bool:
    if os.name == "nt":
        logger.info("Action triggered: lock workstation")
        log_audit("system_action", details={"action": "lock"})
        # Call user32.dll to lock screen
        res = ctypes.windll.user32.LockWorkStation()
        return bool(res)
    else:
        logger.warning("Lock workstation action only supported on Windows.")
        return False

def shutdown_pc(seconds: int = 60) -> bool:
    if os.name == "nt":
        logger.info(f"Action triggered: shutdown PC in {seconds} seconds")
        log_audit("system_action", details={"action": "shutdown", "delay": seconds})
        subprocess.Popen(["shutdown", "/s", "/t", str(seconds), "/f"])
        return True
    return False

def restart_pc(seconds: int = 60) -> bool:
    if os.name == "nt":
        logger.info(f"Action triggered: restart PC in {seconds} seconds")
        log_audit("system_action", details={"action": "restart", "delay": seconds})
        subprocess.Popen(["shutdown", "/r", "/t", str(seconds), "/f"])
        return True
    return False

def open_task_manager() -> bool:
    if os.name == "nt":
        logger.info("Action triggered: open Task Manager")
        log_audit("system_action", details={"action": "taskmgr"})
        subprocess.Popen(["taskmgr"])
        return True
    return False

def cancel_shutdown() -> bool:
    if os.name == "nt":
        logger.info("Action triggered: cancel shutdown")
        log_audit("system_action", details={"action": "cancel_shutdown"})
        subprocess.Popen(["shutdown", "/a"])
        return True
    return False
