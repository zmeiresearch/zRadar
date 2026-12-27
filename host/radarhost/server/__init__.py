"""radard: the bench host service that owns the carrier link (design/UI_PLAN.md). Start: python -m radarhost ... serve."""
DEFAULT_PORT = 8180      # 8080 is taken on balha


def serve(device, host="0.0.0.0", port=DEFAULT_PORT, poll_s=1.0, target="", use_lock=True):
    """Run radard (blocking). use_lock=False for the simulator: it owns no hardware, several may run."""
    import socket

    import uvicorn

    from . import lock
    from .app import create_app

    url = f"http://{socket.gethostname() if host in ('0.0.0.0', '::') else host}:{port}"
    path = lock.acquire(url, target) if use_lock else None
    try:
        device.connect()
        uvicorn.run(create_app(device, poll_s=poll_s), host=host, port=port, log_level="info")
    finally:
        if path:
            lock.release(path)
