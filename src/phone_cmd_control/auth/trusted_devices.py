import os
import json
from datetime import datetime
from phone_cmd_control.config import get_resolved_data_dir, config
from phone_cmd_control.logging_setup import logger

class TrustedDevices:
    def __init__(self):
        self.data_dir = get_resolved_data_dir()
        self.state_dir = os.path.join(self.data_dir, "state")
        self.filepath = os.path.join(self.state_dir, "trusted_devices.json")
        self.devices = {}
        self.last_saved_time = {}
        self.load()

    def load(self):
        if not os.path.exists(self.filepath):
            self.devices = {}
            return
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                self.devices = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load trusted devices: {e}")
            self.devices = {}

    def save(self):
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.devices, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save trusted devices: {e}")

    def is_trusted(self, device_id: str) -> bool:
        return device_id in self.devices

    def add_device(self, device_id: str, device_name: str = "Unknown Mobile"):
        self.devices[device_id] = {
            "device_name": device_name,
            "paired_at": datetime.utcnow().isoformat() + "Z",
            "last_active_at": datetime.utcnow().isoformat() + "Z"
        }
        self.save()
        import time
        self.last_saved_time[device_id] = time.time()
        logger.info(f"Device {device_id} ({device_name}) is now trusted.")

    def update_active(self, device_id: str):
        if device_id in self.devices:
            self.devices[device_id]["last_active_at"] = datetime.utcnow().isoformat() + "Z"
            # We don't save on every request to avoid disk wear. Save at most once every 60 seconds.
            import time
            now = time.time()
            last_saved = self.last_saved_time.get(device_id, 0.0)
            if now - last_saved > 60.0:
                self.save()
                self.last_saved_time[device_id] = now

    def revoke_device(self, device_id: str):
        if device_id in self.devices:
            del self.devices[device_id]
            self.last_saved_time.pop(device_id, None)
            self.save()
            logger.info(f"Device {device_id} revoked.")

    def list_devices(self):
        return self.devices

# Global instance
trusted_devices_store = TrustedDevices()
