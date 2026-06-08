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
        Supports both cmd.exe and powershell/pwsh.
        Returns:
            (input_to_write_to_conpty, path_to_temp_cmd_file_if_created)
        """
        from phone_cmd_control.config import config
        shell_name = os.path.basename(config.terminal.shell).lower()
        is_powershell = "powershell" in shell_name or "pwsh" in shell_name
        
        # Trim leading/trailing whitespaces
        command_text = command_text.strip()
        
        start_tag = self.get_start_tag(command_id)
        end_tag_prefix = self.get_end_tag_prefix(command_id)
        
        # Check if the command is complex (contains newlines or special symbols that make inline execution risky)
        is_complex = "\n" in command_text or "\r" in command_text
        
        if is_powershell:
            if is_complex:
                # Write to temporary .ps1 file
                ps_filename = f"managed-command-{command_id}.ps1"
                ps_path = os.path.join(self.tmp_dir, ps_filename)
                
                content = (
                    f"Write-Output '{start_tag}'\n"
                    f"{command_text}\n"
                    f"$__RPC_EXIT = if ($LASTEXITCODE -eq $null) {{ 0 }} else {{ $LASTEXITCODE }}\n"
                    f"Write-Output \"{end_tag_prefix}:$__RPC_EXIT:$((Get-Location).Path)\"\n"
                )
                
                with open(ps_path, "w", encoding="utf-8") as f:
                    f.write(content)
                    
                logger.info(f"Created temporary PowerShell script: {ps_path}")
                
                # Dot-source the PowerShell script to run it in the current scope
                input_text = f'. "{ps_path}"\n'
                return input_text, ps_path
            else:
                # Simple single-line command in powershell
                input_text = (
                    f"Write-Output '{start_tag}' ; "
                    f"{command_text} ; "
                    f"$__RPC_EXIT = if ($LASTEXITCODE -eq $null) {{ 0 }} else {{ $LASTEXITCODE }} ; "
                    f"Write-Output \"{end_tag_prefix}:$__RPC_EXIT:$((Get-Location).Path)\"\n"
                )
                return input_text, None
        else:
            # CMD wrapping
            if is_complex:
                # Write to temporary .cmd file
                cmd_filename = f"managed-command-{command_id}.cmd"
                cmd_path = os.path.join(self.tmp_dir, cmd_filename)
                
                # Content of the batch script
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
                
                # Quote the path to handle spaces
                input_text = f'"{cmd_path}"\n'
                return input_text, cmd_path
            else:
                # Simple single-line command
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
