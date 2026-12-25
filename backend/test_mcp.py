"""Starts a real server and talks to /mcp like Claude or Cursor would."""
import asyncio
import threading
import time

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

import test_shop  # noqa: F401  (temporary database with the dataset)
from main import app

URL = "http://127.0.0.1:8765"
PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}
TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
         "preview_order", "place_order", "track_order", "cancel_order"}


async def order_over_mcp():
    async with httpx2.AsyncClient() as http:
        token = (await http.post(f"{URL}/api/eval/token", json=PROFILE)).json()["token"]
        assert (await http.post(f"{URL}/mcp", json={})).status_code == 401
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
        async with Client(streamable_http_client(f"{URL}/mcp", http_client=http)) as client:
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == TOOLS
            assert all(t.output_schema for t in tools)

            async def use(name, **args):
                return await client.call_tool(name, args)

            found = (await use("search_restaurants", max_price=300)).structured_content["result"]
            await use("add_to_cart", dish_id=found[0]["matching_dishes"][0]["dish_id"])
            assert (await use("place_order", confirmation_id="fake")).is_error
            preview = (await use("preview_order")).structured_content
            order = await use("place_order", confirmation_id=preview["confirmation_id"])
            assert order.structured_content["status"] == "PLACED"


def test_mcp():
    server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "server did not start"
        time.sleep(0.05)
    try:
        asyncio.run(order_over_mcp())
    finally:
        server.should_exit = True
        thread.join()
