import random
import time
from datetime import datetime, timedelta
from typing import Dict, Tuple
from phone_cmd_control.auth.trusted_devices import trusted_devices_store
from phone_cmd_control.config import config
from phone_cmd_control.logging_setup import logger, log_audit

class PairingManager:
    def __init__(self):
        self.current_code: str = None
        self.code_expires_at: float = 0.0
        # IP -> list of attempt timestamps
        self.attempts: Dict[str, list] = {}

    def generate_code(self) -> str:
        code = f"{random.randint(100000, 999999)}"
        self.current_code = code
        self.code_expires_at = time.time() + config.auth.pairing_code_ttl_seconds
        logger.info(f"Generated new pairing code: {code} (expires at {datetime.fromtimestamp(self.code_expires_at).isoformat()})")
        return code

    def is_rate_limited(self, ip: str) -> bool:
        now = time.time()
        # Clean up attempts older than 60s
        if ip in self.attempts:
            self.attempts[ip] = [t for t in self.attempts[ip] if now - t < 60]
            if not self.attempts[ip]:
                del self.attempts[ip]
                return False
            if len(self.attempts[ip]) >= config.auth.max_pair_attempts_per_minute:
                return True
        return False

    def record_attempt(self, ip: str):
        now = time.time()
        if ip not in self.attempts:
            self.attempts[ip] = []
        self.attempts[ip].append(now)

    def verify(self, ip: str, code: str, device_id: str, device_name: str = "Mobile Browser") -> Tuple[bool, str]:
        """
        Returns (success, message)
        """
        if self.is_rate_limited(ip):
            log_audit("pair_attempt", device_id=device_id, success=False, details={"ip": ip, "reason": "rate_limited"})
            return False, "尝试配对次数过多，请稍后再试。"

        self.record_attempt(ip)

        if not self.current_code:
            log_audit("pair_attempt", device_id=device_id, success=False, details={"ip": ip, "reason": "no_active_code"})
            return False, "配对码未生成或已失效。"

        if time.time() > self.code_expires_at:
            self.current_code = None
            log_audit("pair_attempt", device_id=device_id, success=False, details={"ip": ip, "reason": "code_expired"})
            return False, "配对码已过期，请在电脑端重新生成。"

        if code != self.current_code:
            log_audit("pair_attempt", device_id=device_id, success=False, details={"ip": ip, "reason": "incorrect_code"})
            return False, "配对码错误。"

        # Success: add device to trusted devices and clear pairing code
        trusted_devices_store.add_device(device_id, device_name)
        log_audit("pair_success", device_id=device_id, success=True, details={"ip": ip, "device_name": device_name})
        self.current_code = None
        self.code_expires_at = 0.0
        return True, "配对成功"

# Global pairing manager instance
pairing_manager = PairingManager()
