import os
import sys
import logging
import json
from datetime import datetime

logger = logging.getLogger("phone_cmd_control")
audit_logger = logging.getLogger("phone_cmd_control_audit")

console_handler = None

def setup_logging(data_dir: str, log_level: str = "INFO", console_enabled: bool = True):
    # Resolve env variables in data_dir
    data_dir = os.path.expandvars(data_dir)
    log_dir = os.path.join(data_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)

    # Standard logger setup
    level = getattr(logging, log_level.upper(), logging.INFO)
    logger.setLevel(level)
    
    # Avoid duplicate handlers if setup is called multiple times
    if not logger.handlers:
        formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        # Console handler is optional to avoid printing into attached/foreign consoles.
        global console_handler
        if console_enabled:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)

        # File handler
        log_file = os.path.join(log_dir, "agent.log")
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    # Audit logger setup
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False  # Do not send to parent logger
    if not audit_logger.handlers:
        audit_file = os.path.join(log_dir, "audit.jsonl")
        audit_handler = logging.FileHandler(audit_file, encoding='utf-8')
        
        class JsonLinesFormatter(logging.Formatter):
            def format(self, record):
                if isinstance(record.msg, dict):
                    log_data = record.msg
                else:
                    log_data = {"message": record.getMessage()}
                if "timestamp" not in log_data:
                    log_data["timestamp"] = datetime.utcnow().isoformat() + "Z"
                return json.dumps(log_data, ensure_ascii=False)

        audit_handler.setFormatter(JsonLinesFormatter())
        audit_logger.addHandler(audit_handler)

def disable_console_logging():
    global console_handler
    if console_handler is not None:
        try:
            if console_handler in logger.handlers:
                logger.removeHandler(console_handler)
            console_handler.close()
        except Exception:
            pass
        finally:
            console_handler = None

def enable_console_logging():
    global console_handler
    if console_handler is None:
        try:
            formatter = logging.Formatter(
                '[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
            logger.info("Console logging re-enabled.")
        except Exception:
            pass

def log_audit(action: str, device_id: str = None, success: bool = True, details: dict = None):
    audit_data = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "action": action,
        "device_id": device_id,
        "success": success,
        **(details or {})
    }
    audit_logger.info(audit_data)
    # Also log to main log for visibility
    logger.info(f"AUDIT: {action} | Device: {device_id} | Success: {success} | Details: {details or {}}")
