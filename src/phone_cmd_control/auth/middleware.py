from aiohttp import web
from phone_cmd_control.auth.sessions import session_manager
from phone_cmd_control.logging_setup import logger

# Cookie name for session storage
SESSION_COOKIE_NAME = "phone_cmd_session"

@web.middleware
async def auth_middleware(request: web.Request, handler):
    path = request.path
    
    # Exempt roots and static paths
    is_exempt = (
        path == "/"
        or path.startswith("/assets/")
        or path == "/api/pair"
        or path == "/favicon.ico"
    )
    
    if is_exempt:
        return await handler(request)
        
    # Check session cookie
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    device_id = session_manager.validate_session(session_id)
    
    if not device_id:
        logger.warning(f"Unauthorized access attempt to {path} from IP {request.remote}")
        
        # If it's a websocket request or api request, return 401 JSON error
        if path.startswith("/ws/") or path.startswith("/api/"):
            return web.json_response({
                "type": "error",
                "data": {
                    "code": "AUTH_REQUIRED",
                    "message": "未登录或会话已过期，请重新配对。"
                }
            }, status=401)
            
        # For page requests, redirect to login page (which is just "/" since it's a single page app)
        return web.HTTPFound("/")
        
    # Set device_id in request context
    request["device_id"] = device_id
    request["session_id"] = session_id
    return await handler(request)
