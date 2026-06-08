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
        
        # Byte buffer for stream slicing and tag stripping
        self.byte_buffer = b""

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

        self.byte_buffer += data

        # Decode chunk to search for tags in text_buffer
        try:
            chunk_text = data.decode("utf-8", errors="ignore")
        except Exception:
            chunk_text = ""

        self.text_buffer += chunk_text
        if len(self.text_buffer) > self.max_buffer_len:
            self.text_buffer = self.text_buffer[-self.max_buffer_len:]

        state_changed = False
        
        # 1. Search for start and end tags in string buffer for state logic
        if self.active_command_id:
            command_id = self.active_command_id
            start_tag = f"__RPC_START_{self.session_marker}__:{command_id}"
            
            # Search for start tag
            if start_tag in self.text_buffer and command_id not in self.processed_starts:
                self.processed_starts.add(command_id)
                logger.info(f"Command tracker: detected start of command {command_id}")
                if self.started_callback:
                    try:
                        self.started_callback(command_id)
                    except Exception as e:
                        logger.error(f"Error in started_callback: {e}")
                state_changed = True

            # Search for end tag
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

        # 2. Process and strip tags in the byte stream
        emit_len = len(self.byte_buffer)
        
        # We check active command or even recently finished commands if we need to clean them.
        # To be safe, we dynamically check the tag patterns matching the current session marker.
        if self.active_command_id or any(self.processed_starts):
            # We resolve active command_id or use the last processed starts to determine tag values
            cmd_ids = []
            if self.active_command_id:
                cmd_ids.append(self.active_command_id)
            cmd_ids.extend(list(self.processed_starts))
            
            # Deduplicate
            cmd_ids = list(set(cmd_ids))
            
            for cid in cmd_ids:
                start_tag = f"__RPC_START_{self.session_marker}__:{cid}"
                end_prefix = f"__RPC_END_{self.session_marker}__:{cid}:"
                
                start_tag_bytes = start_tag.encode("utf-8")
                end_prefix_bytes = end_prefix.encode("utf-8")
                
                # Strip start tag if fully present
                if start_tag_bytes in self.byte_buffer:
                    self.byte_buffer = self.byte_buffer.replace(start_tag_bytes, b"")
                    emit_len = len(self.byte_buffer)
                    
                # Strip end tag if fully present (up to newline/return)
                if end_prefix_bytes in self.byte_buffer:
                    idx = self.byte_buffer.find(end_prefix_bytes)
                    if idx != -1:
                        # Find end of the line containing the end tag
                        end_idx = self.byte_buffer.find(b"\n", idx)
                        if end_idx == -1:
                            end_idx = self.byte_buffer.find(b"\r", idx)
                        if end_idx != -1:
                            self.byte_buffer = self.byte_buffer[:idx] + self.byte_buffer[end_idx + 1:]
                            emit_len = len(self.byte_buffer)
                        else:
                            # Hold back from idx onwards since the rest of the end tag is still arriving
                            emit_len = min(emit_len, idx)
                            
                # Check for partial prefix matches at the very end of byte_buffer
                # (to prevent split-tag transmission)
                max_prefix_len = max(len(start_tag_bytes), len(end_prefix_bytes))
                hold_back = 0
                for i in range(min(emit_len, max_prefix_len - 1), 0, -1):
                    suffix = self.byte_buffer[emit_len - i : emit_len]
                    if start_tag_bytes.startswith(suffix) or end_prefix_bytes.startswith(suffix):
                        hold_back = i
                        break
                emit_len -= hold_back

        emit_bytes = self.byte_buffer[:emit_len]
        self.byte_buffer = self.byte_buffer[emit_len:]

        return emit_bytes, state_changed
