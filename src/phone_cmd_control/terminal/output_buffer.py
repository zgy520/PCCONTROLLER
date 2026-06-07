from collections import deque
from typing import Optional, Tuple
from phone_cmd_control.logging_setup import logger

class OutputBuffer:
    def __init__(self, max_bytes: int = 5242880):
        self.max_bytes = max_bytes
        # Deque of tuples: (start_seq, data_bytes)
        self.chunks = deque()
        self.total_bytes = 0
        self.current_sequence = 0  # Monotonically increasing byte sequence

    def append(self, data: bytes):
        if not data:
            return
        
        length = len(data)
        start_seq = self.current_sequence
        self.chunks.append((start_seq, data))
        self.total_bytes += length
        self.current_sequence += length
        
        # Evict old chunks if exceeding max_bytes
        while self.total_bytes > self.max_bytes and len(self.chunks) > 1:
            _, evicted_data = self.chunks.popleft()
            self.total_bytes -= len(evicted_data)

    def get_data_since(self, seq: int) -> Optional[bytes]:
        """
        Returns the byte stream starting from sequence number `seq` up to current.
        If `seq` is too old (already evicted), returns None, indicating a full resync is needed.
        """
        if seq == self.current_sequence:
            return b""
            
        if seq > self.current_sequence:
            # Client has a sequence number in the future? This shouldn't happen, force resync.
            logger.warning(f"Client requested future sequence {seq} (current is {self.current_sequence})")
            return None

        if not self.chunks:
            # Buffer is empty but client wants non-zero sequence? Force resync.
            return None if seq > 0 else b""

        # Check if the requested sequence is already evicted
        first_chunk_seq, _ = self.chunks[0]
        if seq < first_chunk_seq:
            logger.warning(f"Client requested sequence {seq} which has been evicted. Oldest in buffer is {first_chunk_seq}.")
            return None

        # Build output slice
        result = []
        for start_seq, data in self.chunks:
            chunk_len = len(data)
            end_seq = start_seq + chunk_len
            if end_seq <= seq:
                continue
            
            # This chunk overlaps with the requested range
            offset = max(0, seq - start_seq)
            result.append(data[offset:])
            
        return b"".join(result)

    def get_snapshot(self) -> Tuple[int, bytes]:
        """
        Returns the entire buffer and its starting sequence number.
        """
        if not self.chunks:
            return self.current_sequence, b""
        
        first_seq = self.chunks[0][0]
        data = b"".join(chunk[1] for chunk in self.chunks)
        return first_seq, data

    def clear(self):
        self.chunks.clear()
        self.total_bytes = 0
        logger.info("Output buffer cleared.")
