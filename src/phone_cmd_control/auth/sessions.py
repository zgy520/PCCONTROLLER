import secrets
import time
from typing import Dict, Optional
from phone_cmd_control.auth.trusted_devices import trusted_devices_store
from phone_cmd_control.config import config
from phone_cmd_control.logging_setup import logger

class SessionManager:
    def __init__(self):
        # session_id -> {device_id, expires_at}
        self.sessions: Dict[str, dict] = {}

    def create_session(self, device_id: str) -> str:
        session_id = secrets.token_hex(32)
        expires_at = time.time() + config.auth.session_ttl_seconds
        self.sessions[session_id] = {
            "device_id": device_id,
            "expires_at": expires_at
        }
        logger.info(f"Created session {session_id} for device {device_id} (expires in {config.auth.session_ttl_seconds}s)")
        return session_id

    def validate_session(self, session_id: str) -> Optional[str]:
        """
        Returns device_id if valid, or None if invalid or expired.
        """
        if not session_id or session_id not in self.sessions:
            return None
        
        session = self.sessions[session_id]
        if time.time() > session["expires_at"]:
            logger.info(f"Session {session_id} has expired.")
            del self.sessions[session_id]
            return None
        
        # Verify the device is still trusted
        device_id = session["device_id"]
        if not trusted_devices_store.is_trusted(device_id):
            logger.warning(f"Session {session_id} belongs to untrusted device {device_id}. Revoking.")
            del self.sessions[session_id]
            return None
        
        # Update last active time for the device
        trusted_devices_store.update_active(device_id)
        return device_id

    def revoke_session(self, session_id: str):
        if session_id in self.sessions:
            logger.info(f"Revoking session {session_id}")
            del self.sessions[session_id]

    def revoke_all_sessions_for_device(self, device_id: str):
        to_remove = [sid for sid, s in self.sessions.items() if s["device_id"] == device_id]
        for sid in to_remove:
            del self.sessions[sid]
        logger.info(f"Revoked all ({len(to_remove)}) sessions for device {device_id}")

    def revoke_all_sessions(self):
        self.sessions.clear()
        logger.info("Revoked all active sessions.")

# Global instance
session_manager = SessionManager()
