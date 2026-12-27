
import asyncio
import traceback
import getpass
import httpx
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    token = getpass.getpass("Enter your evaluation token: ").strip()

    if not token:
        print("Token cannot be empty.")
        return

    url = "http://127.0.0.1:8001/mcp"

    print("\nConnecting to Twiggy MCP server...")

    try:
        headers = {"Authorization": f"Bearer {token}"}

        async with httpx.AsyncClient(
            headers=headers,
            timeout=30.0
        ) as http_client:

            async with streamable_http_client(
                url=url,
                http_client=http_client
            ) as (read_stream, write_stream):

                async with ClientSession(
                    read_stream,
                    write_stream
                ) as session:

                    await session.initialize()
                    print("\nSUCCESS: MCP connection established!")

                    result = await session.list_tools()

                    print("\n========== MCP TOOLS ==========")
                    for tool in result.tools:
                        print("OK:", tool.name)

                    print("\nTotal tools:", len(result.tools))

                    expected_tools = {
                        "search_restaurants",
                        "get_menu",
                        "add_to_cart",
                        "view_cart",
                        "preview_order",
                        "place_order",
                        "track_order",
                        "cancel_order"
                    }

                    actual_tools = {tool.name for tool in result.tools}

                    if not expected_tools.issubset(actual_tools):
                        print("MISSING TOOLS:", expected_tools - actual_tools)
                        return

                    print("\nSUCCESS: All 8 required tools found!")

                    # Restaurant search test
                    print("\n========== RESTAURANT SEARCH ==========")

                    search_result = await session.call_tool(
                        "search_restaurants",
                        {"city": "Bengaluru"}
                    )

                    if search_result.is_error:
                        print("Restaurant search failed.")
                    else:
                        print("SUCCESS: Restaurant search executed!")
                        for item in search_result.content:
                            if hasattr(item, "text"):
                                print(item.text)

                    # Menu test
                    print("\n========== MENU TEST ==========")

                    menu_result = await session.call_tool(
                        "get_menu",
                        {"restaurant_id": "R001"}
                    )

                    if menu_result.is_error:
                        print("Menu test failed.")
                    else:
                        print("SUCCESS: Restaurant menu retrieved!")
                        for item in menu_result.content:
                            if hasattr(item, "text"):
                                print(item.text)

                    # Add safe vegetarian dish
                    print("\n========== ADD TO CART TEST ==========")

                    add_result = await session.call_tool(
                        "add_to_cart",
                        {
                            "dish_id": "D0005",
                            "quantity": 1
                        }
                    )

                    for item in add_result.content:
                        if hasattr(item, "text"):
                            print(item.text)

                    # View cart
                    print("\n========== VIEW CART TEST ==========")

                    cart_result = await session.call_tool(
                        "view_cart",
                        {}
                    )

                    for item in cart_result.content:
                        if hasattr(item, "text"):
                            print(item.text)

                    # Test peanut allergy protection
                    print("\n========== ALLERGEN SAFETY TEST ==========")

                    safety_result = await session.call_tool(
                        "add_to_cart",
                        {
                            "dish_id": "D0010",
                            "quantity": 1
                        }
                    )

                    print("Is error:", safety_result.is_error)

                    for item in safety_result.content:
                        if hasattr(item, "text"):
                            print(item.text)

                    print("\n========== TEST COMPLETED ==========")

    except Exception as error:
        print("\nMCP TEST FAILED")
        print("Error:", type(error).__name__, str(error))
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
