from aiohttp import web
from phone_cmd_control.config import config
from phone_cmd_control.logging_setup import logger

def validate_origin(origin: str) -> bool:
    """
    Validates if the provided Origin header is allowed.
    """
    allowed = config.network.allowed_origins
    
    # If no allowed origins specified, permit all (default behavior for easy local and LAN usage)
    if not allowed:
        return True
        
    if not origin:
        # Some clients (like mobile HTTP clients) might not send an Origin header.
        # But WebSockets from browsers always send Origin. We require it if origins are restricted.
        return False

    # Check matches (e.g., matching subdomains or exact matches)
    for allowed_origin in allowed:
        if origin == allowed_origin:
            return True
        # Support tailnet matches if needed, or simple wildcard matching
        if allowed_origin.startswith("*."):
            suffix = allowed_origin[1:] # e.g. .example-tailnet.ts.net
            if origin.endswith(suffix):
                return True
                
    logger.warning(f"Origin rejected: {origin}. Allowed: {allowed}")
    return False

def check_origin_middleware(request: web.Request) -> bool:
    origin = request.headers.get("Origin")
    return validate_origin(origin)
