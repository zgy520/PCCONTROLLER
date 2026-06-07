import os
import secrets
from typing import Tuple, Optional
from phone_cmd_control.logging_setup import logger

class CommandWrapper:
    def __init__(self, session_marker: str, tmp_dir: str):
        self.session_marker = session_marker
        self.tmp_dir = os.path.abspath(tmp_dir)
        os.makedirs(self.tmp_dir, exist_ok=True)

    def get_start_tag(self, command_id: str) -> str:
        return f"__RPC_START_{self.session_marker}__:{command_id}"

    def get_end_tag_prefix(self, command_id: str) -> str:
        return f"__RPC_END_{self.session_marker}__:{command_id}"

    def wrap(self, command_id: str, command_text: str) -> Tuple[str, Optional[str]]:
        """
        Wraps a command with start and end markers to track execution status and exit code.
        Returns:
            (input_to_write_to_conpty, path_to_temp_cmd_file_if_created)
        """
        # Trim leading/trailing whitespaces
        command_text = command_text.strip()
        
        start_tag = self.get_start_tag(command_id)
        end_tag_prefix = self.get_end_tag_prefix(command_id)
        
        # Check if the command is complex (contains newlines or special symbols that make inline execution risky)
        is_complex = "\n" in command_text or "\r" in command_text
        
        if is_complex:
            # Write to temporary .cmd file
            cmd_filename = f"managed-command-{command_id}.cmd"
            cmd_path = os.path.join(self.tmp_dir, cmd_filename)
            
            # Content of the batch script
            # We use @echo off to prevent echoing our own tracking instructions, but we want the user's commands to run normally
            # Note: We must NOT use 'setlocal' otherwise 'cd' and environment changes won't persist to the parent shell.
            # If the user command itself has exit, it will close the cmd.exe process, which is tracked.
            content = (
                f"@echo off\n"
                f"echo {start_tag}\n"
                f"@echo on\n"
                f"{command_text}\n"
                f"@echo off\n"
                f"set \"__RPC_EXIT=%ERRORLEVEL%\"\n"
                f"call echo {end_tag_prefix}:%__RPC_EXIT%:%CD%\n"
            )
            
            with open(cmd_path, "w", encoding="utf-8") as f:
                f.write(content)
                
            logger.info(f"Created temporary command script: {cmd_path}")
            
            # To run it, we write the path of the script to CMD.
            # Quote the path to handle spaces
            input_text = f'"{cmd_path}"\n'
            return input_text, cmd_path
        else:
            # Simple single-line command
            # We run it inline. We use '@' to suppress echoing of our tracking echoes.
            # We separate with '&' so that the end tag prints even if the command fails.
            input_text = (
                f"@echo {start_tag} & "
                f"{command_text} & "
                f"@set \"__RPC_EXIT=%ERRORLEVEL%\" & "
                f"@call echo {end_tag_prefix}:%__RPC_EXIT%:%CD%\n"
            )
            return input_text, None
            
    def cleanup_temp_file(self, filepath: str):
        if filepath and os.path.exists(filepath):
            try:
                os.remove(filepath)
                logger.info(f"Deleted temporary command script: {filepath}")
            except Exception as e:
                logger.warning(f"Failed to delete temporary command script {filepath}: {e}")
