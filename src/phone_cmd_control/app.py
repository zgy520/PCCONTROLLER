import asyncio
import socket
import time
import sys
import os

# Bypass system proxies to prevent local traffic interception
os.environ['NO_PROXY'] = '*'
os.environ['no_proxy'] = '*'
for env_var in ['http_proxy', 'https_proxy', 'all_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY']:
    os.environ.pop(env_var, None)

from aiohttp import web
from phone_cmd_control.config import config, get_resolved_data_dir
from phone_cmd_control.logging_setup import setup_logging, logger, log_audit
from phone_cmd_control.auth.pairing import pairing_manager
from phone_cmd_control.auth.middleware import auth_middleware
from phone_cmd_control.web.routes import setup_routes
from phone_cmd_control.web.ws_control import ws_control_handler, register_session_broadcasts
from phone_cmd_control.web.ws_terminal import ws_terminal_handler, register_terminal_broadcasts
from phone_cmd_control.terminal.manager import session_manager_instance

def get_local_ips() -> list:
    ips = []
    try:
        hostname = socket.gethostname()
        _, _, ip_list = socket.gethostbyname_ex(hostname)
        for ip in ip_list:
            if not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    
    # Fallback/alternative using UDP socket connection
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        if ip not in ips:
            ips.append(ip)
        s.close()
    except Exception:
        pass
        
    return ips

async def print_pairing_codes_loop():
    """
    Background loop that prints a new pairing code every time the previous one expires,
    until at least one device is successfully trusted/connected.
    """
    try:
        while True:
            # Check if we already have trusted devices
            # If not, or if we want to display it on launch, we generate a code.
            # We will generate a pairing code and print it.
            code = pairing_manager.generate_code()
            
            ips = get_local_ips()
            port = config.network.port
            
            print("\n" + "=" * 50)
            print("         PHONE REMOTE PC CONTROL AGENT")
            print("=" * 50)
            print(f"Network Mode: {config.network.mode.upper()}")
            print("Access URLs from your mobile browser:")
            print(f"  Local:   http://localhost:{port}")
            for ip in ips:
                print(f"  LAN IP:  http://{ip}:{port}")
            print("-" * 50)
            print(f"  PAIRING CODE:  [ {code} ]")
            print(f"  Expires in:    {config.auth.pairing_code_ttl_seconds} seconds")
            print("=" * 50 + "\n")
            
            # Wait for code to expire
            await asyncio.sleep(config.auth.pairing_code_ttl_seconds)
    except asyncio.CancelledError:
        pass

async def on_startup(app: web.Application):
    # Setup logger directory
    data_dir = get_resolved_data_dir()
    os.makedirs(data_dir, exist_ok=True)
    setup_logging(data_dir, config.app.log_level, config.logging.console)
    
    logger.info("Initializing Phone PC Control Agent...")
    
    # Initialize terminal session and hook broadcasts
    session = session_manager_instance.get_or_create_session()
    register_session_broadcasts(session)
    register_terminal_broadcasts(session)
    
    # Start pairing code printing loop
    app["pairing_task"] = asyncio.create_task(print_pairing_codes_loop())
    
    log_audit("agent_startup", success=True, details={"host": config.network.host, "port": config.network.port})

async def on_cleanup(app: web.Application):
    logger.info("Shutting down Agent...")
    # Stop pairing loop
    if "pairing_task" in app:
        app["pairing_task"].cancel()
        
    # Shut down terminal sessions and recycle process tree
    session_manager_instance.shutdown()
    
    # Save any final device activity updates to disk
    try:
        from phone_cmd_control.auth.trusted_devices import trusted_devices_store
        trusted_devices_store.save()
    except Exception as e:
        logger.error(f"Failed to save trusted devices on cleanup: {e}")
        
    log_audit("agent_shutdown", success=True)

def create_app() -> web.Application:
    # Initialize aiohttp application with auth middleware
    app = web.Application(middlewares=[auth_middleware])
    
    # Setup standard routes
    setup_routes(app)
    
    # Setup WebSocket routes
    app.router.add_get("/ws/control", ws_control_handler)
    app.router.add_get("/ws/terminal", ws_terminal_handler)
    
    # App hooks
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    
    return app

def main():
    app = create_app()
    
    host = config.network.host
    port = config.network.port
    
    # In Tailscale mode, if specified to only listen on localhost, bind to 127.0.0.1
    if config.network.mode == "tailscale":
        host = "127.0.0.1"
    
    web.run_app(app, host=host, port=port)

if __name__ == "__main__":
    main()
