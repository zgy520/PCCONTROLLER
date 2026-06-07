import time
import psutil
from phone_cmd_control.config import config
from phone_cmd_control.terminal.manager import session_manager_instance

AGENT_START_TIME = time.time()

def get_system_stats() -> dict:
    """
    Returns a dictionary of current CPU, Memory, and uptime statistics.
    """
    # System uptime
    boot_time = psutil.boot_time()
    system_uptime_seconds = time.time() - boot_time
    
    # Agent uptime
    agent_uptime_seconds = time.time() - AGENT_START_TIME
    
    # CPU and Memory
    cpu_percent = psutil.cpu_percent(interval=None)
    memory = psutil.virtual_memory()
    
    # Get active session info
    session = session_manager_instance.session
    cmd_pid = session.shell_pid if session else None
    
    return {
        "cpuPercent": cpu_percent,
        "memoryPercent": memory.percent,
        "memoryUsedMb": int(memory.used / (1024 * 1024)),
        "memoryTotalMb": int(memory.total / (1024 * 1024)),
        "systemUptimeSec": int(system_uptime_seconds),
        "agentUptimeSec": int(agent_uptime_seconds),
        "cmdPid": cmd_pid,
        "controllerDeviceId": session_manager_instance.controller_device_id,
        "networkMode": config.network.mode
    }
