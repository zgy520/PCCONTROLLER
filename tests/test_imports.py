# Verify all modules can be imported without errors
import sys
import os

# Add src to python path just in case
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

def test_imports():
    try:
        from phone_cmd_control.config import config
        from phone_cmd_control.logging_setup import setup_logging
        from phone_cmd_control.auth.pairing import pairing_manager
        from phone_cmd_control.auth.sessions import session_manager
        from phone_cmd_control.auth.trusted_devices import trusted_devices_store
        from phone_cmd_control.auth.middleware import auth_middleware
        from phone_cmd_control.terminal.session import TerminalSession
        from phone_cmd_control.terminal.manager import session_manager_instance
        from phone_cmd_control.terminal.output_buffer import OutputBuffer
        from phone_cmd_control.terminal.command_tracker import CommandTracker
        from phone_cmd_control.terminal.command_wrapper import CommandWrapper
        from phone_cmd_control.terminal.key_mapping import translate_key
        from phone_cmd_control.terminal.job_object import WindowsJobObject
        from phone_cmd_control.monitoring.system_stats import get_system_stats
        from phone_cmd_control.actions.registry import ACTIONS
        from phone_cmd_control.security.origin import validate_origin
        from phone_cmd_control.web.routes import setup_routes
        from phone_cmd_control.web.ws_control import ws_control_handler
        from phone_cmd_control.web.ws_terminal import ws_terminal_handler
        
        print("SUCCESS: All modules imported successfully without errors!")
    except Exception as e:
        print(f"FAILED: Import error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    test_imports()
