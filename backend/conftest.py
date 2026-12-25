"""One real server shared by all tests that need it."""
import os
import threading
import time

import pytest
import uvicorn


@pytest.fixture(scope="session")
def server_url():
    import test_shop  # noqa: F401  (temporary database with the dataset)
    from main import app

    os.environ["PORT"] = "8765"  # tells Genie where /mcp is
    server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "server did not start (is port 8765 in use?)"
        time.sleep(0.05)
    yield "http://127.0.0.1:8765"
    server.should_exit = True
    thread.join()
