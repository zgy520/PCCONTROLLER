import re
from typing import Callable, Optional, Tuple
from phone_cmd_control.logging_setup import logger

class CommandTracker:
    def __init__(self, session_marker: str):
        self.session_marker = session_marker
        self.active_command_id: Optional[str] = None
        self.started_callback: Optional[Callable[[str], None]] = None
        self.finished_callback: Optional[Callable[[str, int, str], None]] = None
        
        # Sliding buffer for tag matching
        self.text_buffer = ""
        self.max_buffer_len = 16384
        
        # Track which tags we have already processed to avoid double triggers from echoed inputs
        self.processed_starts = set()
        self.processed_ends = set()

    def set_callbacks(self, on_started: Callable[[str], None], on_finished: Callable[[str, int, str], None]):
        self.started_callback = on_started
        self.finished_callback = on_finished

    def reset_for_command(self, command_id: str):
        self.active_command_id = command_id

    def handle_output(self, data: bytes) -> Tuple[bytes, bool]:
        """
        Processes a byte chunk, detects start/end tags, and returns:
            (stripped_bytes, state_changed)
        """
        if not data:
            return data, False

        # Decode chunk to search for tags
        try:
            chunk_text = data.decode("utf-8", errors="ignore")
        except Exception:
            chunk_text = ""

        self.text_buffer += chunk_text
        if len(self.text_buffer) > self.max_buffer_len:
            self.text_buffer = self.text_buffer[-self.max_buffer_len:]

        state_changed = False
        stripped_data = data

        if self.active_command_id:
            command_id = self.active_command_id
            start_tag = f"__RPC_START_{self.session_marker}__:{command_id}"
            end_prefix = f"__RPC_END_{self.session_marker}__:{command_id}:"

            # 1. Search for start tag
            if start_tag in self.text_buffer and command_id not in self.processed_starts:
                self.processed_starts.add(command_id)
                logger.info(f"Command tracker: detected start of command {command_id}")
                if self.started_callback:
                    try:
                        self.started_callback(command_id)
                    except Exception as e:
                        logger.error(f"Error in started_callback: {e}")
                state_changed = True

            # 2. Search for end tag: rf"__RPC_END_{marker}__:{command_id}:(\-?\d+):([^\r\n]*)"
            end_pattern = rf"__RPC_END_{self.session_marker}__:{command_id}:(\-?\d+):([^\r\n]*)"
            match = re.search(end_pattern, self.text_buffer)
            if match and command_id not in self.processed_ends:
                self.processed_ends.add(command_id)
                exit_code = int(match.group(1))
                work_dir = match.group(2).strip()
                logger.info(f"Command tracker: detected end of command {command_id} with exit code {exit_code}, dir {work_dir}")
                
                # Reset active command
                self.active_command_id = None
                
                if self.finished_callback:
                    try:
                        self.finished_callback(command_id, exit_code, work_dir)
                    except Exception as e:
                        logger.error(f"Error in finished_callback: {e}")
                state_changed = True

            # 3. Strip tags from output byte stream for premium visual quality in xterm.js
            # Convert tags to bytes for matching
            start_tag_bytes = start_tag.encode("utf-8")
            if start_tag_bytes in stripped_data:
                # Remove the tag and any surrounding newlines/returns if possible
                stripped_data = stripped_data.replace(start_tag_bytes, b"")
                # Also clean up trailing/leading control chars if they exist next to it
                # (Simple replacement is safest to not mess up escape sequences)

            end_prefix_bytes = end_prefix.encode("utf-8")
            if end_prefix_bytes in stripped_data:
                # The end tag is variable length (has exit code and path). We locate its start index.
                idx = stripped_data.find(end_prefix_bytes)
                if idx != -1:
                    # Find end of the line containing the end tag
                    end_idx = stripped_data.find(b"\n", idx)
                    if end_idx == -1:
                        end_idx = stripped_data.find(b"\r", idx)
                    if end_idx == -1:
                        end_idx = len(stripped_data)
                    else:
                        end_idx += 1  # include the newline character
                    # Strip it
                    stripped_data = stripped_data[:idx] + stripped_data[end_idx:]

        return stripped_data, state_changed
