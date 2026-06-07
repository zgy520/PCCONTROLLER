from typing import Callable, Dict, Any
from phone_cmd_control.actions.builtin import (
    lock_workstation,
    shutdown_pc,
    restart_pc,
    open_task_manager,
    cancel_shutdown
)
from phone_cmd_control.logging_setup import logger

# Type definition for action handlers
ActionHandler = Callable[..., Any]

ACTIONS: Dict[str, ActionHandler] = {
    "lock": lock_workstation,
    "shutdown": shutdown_pc,
    "restart": restart_pc,
    "taskmgr": open_task_manager,
    "cancel_shutdown": cancel_shutdown
}

def execute_action(action_id: str, *args, **kwargs) -> bool:
    if action_id not in ACTIONS:
        logger.warning(f"Attempted to execute unregistered action: {action_id}")
        return False
    
    try:
        handler = ACTIONS[action_id]
        # Execute handler
        handler(*args, **kwargs)
        return True
    except Exception as e:
        logger.error(f"Error executing action {action_id}: {e}", exc_info=True)
        return False
