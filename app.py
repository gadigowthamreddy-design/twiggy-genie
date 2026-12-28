
import asyncio
import json
import traceback
import httpx
import streamlit as st

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Twiggy Genie",
    page_icon="🍔",
    layout="wide"
)

st.title("🍔 Twiggy Genie")
st.caption("Order food using your AI assistant")


# ==========================================
# SESSION STATE
# ==========================================

defaults = {
    "token": "",
    "messages": [],
    "restaurants": [],
    "selected_restaurant": None,
    "menu_data": None,
    "cart_data": None,
    "preview": None,
    "confirmation_id": None,
    "order_id": None,
    "navigation": "💬 Genie Chat"
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ==========================================
# ERROR REPORTING
# ==========================================

def show_full_error(error):

    st.error(f"Error: {error!r}")

    st.subheader("Detailed error")

    def inspect_error(err, level=0):

        prefix = "  " * level
        st.code(prefix + repr(err))

        if isinstance(err, BaseExceptionGroup):
            for sub_error in err.exceptions:
                inspect_error(sub_error, level + 1)

        if err.__cause__:
            st.write("Original cause:")
            inspect_error(err.__cause__, level + 1)

        elif err.__context__:
            st.write("Exception context:")
            inspect_error(err.__context__, level + 1)

    inspect_error(error)

    with st.expander("Full technical traceback"):
        st.code(
            "".join(
                traceback.format_exception(
                    type(error),
                    error,
                    error.__traceback__
                )
            )
        )


# ==========================================
# MCP CONNECTION
# ==========================================

MCP_URL = "https://twiggy-genie-3ht0.onrender.com/mcp"


async def mcp_call(tool_name, arguments=None):

    token = st.session_state.token.strip()

    if not token:
        raise RuntimeError(
            "Please enter your evaluation token."
        )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with httpx.AsyncClient(
        headers=headers,
        timeout=60
    ) as client:

        async with streamable_http_client(
            url=MCP_URL,
            http_client=client
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                await session.initialize()

                result = await session.call_tool(
                    tool_name,
                    arguments or {}
                )

                is_error = getattr(
                    result,
                    "is_error",
                    getattr(result, "isError", False)
                )

                if is_error:

                    messages = [
                        item.text
                        for item in result.content
                        if hasattr(item, "text")
                    ]

                    raise RuntimeError(
                        "\n".join(messages)
                        or "MCP tool returned an error."
                    )

                structured = getattr(
                    result,
                    "structuredContent",
                    getattr(
                        result,
                        "structured_content",
                        None
                    )
                )

                if structured is not None:
                    return structured

                for item in result.content:

                    if hasattr(item, "text"):

                        try:
                            return json.loads(item.text)

                        except (ValueError, TypeError):
                            return item.text

                return {}


def call_tool(name, args=None):

    return asyncio.run(
        mcp_call(name, args)
    )


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def get_restaurant_id(restaurant):
    return restaurant.get("id")


def get_dishes(menu):

    if isinstance(menu, list):
        return menu

    if not isinstance(menu, dict):
        return []

    dishes = menu.get("dishes", [])

    if isinstance(dishes, list):
        return dishes

    return []


# ==========================================
# SIDEBAR
# ==========================================

with st.sidebar:

    st.header("👤 Account")

    st.session_state.token = st.text_input(
        "Evaluation Token",
        value=st.session_state.token,
        type="password"
    ).strip()

    st.caption("Enter your evaluation token.")

    st.divider()

    # ======================================
    # FOOD PROFILE FORM
    # ======================================

    st.header("👤 Food Profile")

    st.write(
        "Save your delivery and food preferences "
        "before adding dishes to your cart."
    )

    with st.form("profile_form"):

        profile_name = st.text_input(
            "Your Name",
            placeholder="Enter your name"
        )

        profile_address = st.text_input(
            "Delivery Address",
            placeholder="Enter your delivery address"
        )

        profile_city = st.text_input(
            "City",
            value="Bengaluru"
        )

        profile_diet = st.selectbox(
            "Dietary Preference",
            ["veg", "nonveg", "jain", "eggetarian"]
        )

        profile_allergens = st.text_input(
            "Allergens (comma separated)",
            placeholder="peanut, milk, tree nuts"
        )

        profile_budget = st.number_input(
            "Food Budget (₹)",
            min_value=1.0,
            value=500.0,
            step=50.0
        )

        save_profile_button = st.form_submit_button(
            "💾 Save Profile",
            use_container_width=True
        )

    if save_profile_button:

        if not st.session_state.token:
            st.error("Please enter your evaluation token first.")

        elif not profile_name.strip():
            st.error("Please enter your name.")

        elif not profile_address.strip():
            st.error("Please enter your delivery address.")

        elif not profile_city.strip():
            st.error("Please enter your city.")

        else:

            try:

                with st.spinner("Saving your food profile..."):

                    result = call_tool(
                        "save_profile",
                        {
                            "name": profile_name.strip(),
                            "address": profile_address.strip(),
                            "city": profile_city.strip(),
                            "diet": profile_diet,
                            "allergens": profile_allergens,
                            "budget": profile_budget
                        }
                    )

                st.success("✅ Food profile saved successfully!")

                st.json(result)

            except Exception as error:

                show_full_error(error)

    st.divider()

    st.caption("MCP Server: Render (Online)")

    if st.button("Clear Session", use_container_width=True):

        for key, value in defaults.items():
            st.session_state[key] = value

        st.rerun()


# ==========================================
# TOKEN CHECK
# ==========================================

if not st.session_state.token:

    st.warning(
        "Enter your evaluation token in the sidebar."
    )

    st.stop()


# ==========================================
# NAVIGATION
# ==========================================

pages = [
    "💬 Genie Chat",
    "🍽️ Restaurants",
    "🛒 Cart & Order",
    "📦 Track Order"
]

page = st.radio(
    "Navigation",
    pages,
    key="navigation",
    horizontal=True,
    label_visibility="collapsed"
)


# ==========================================
# PAGE 1: CHAT
# ==========================================

if page == "💬 Genie Chat":

    st.subheader("Ask Twiggy Genie")

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):
            st.write(message["content"])

    prompt = st.chat_input(
        "Find restaurants or check my cart..."
    )

    if prompt:

        st.session_state.messages.append({
            "role": "user",
            "content": prompt
        })

        try:

            text = prompt.lower()

            if any(word in text for word in [
                "restaurant",
                "food",
                "find",
                "hotel"
            ]):

                result = call_tool(
                    "search_restaurants",
                    {"city": "Bengaluru"}
                )

                restaurants = result.get(
                    "restaurants",
                    []
                )

                st.session_state.restaurants = restaurants

                answer = (
                    f"Found {len(restaurants)} restaurants. "
                    "Open Restaurants to browse menus."
                )

            elif "cart" in text:

                result = call_tool("view_cart")

                answer = f"Your cart details: {result}"

            else:

                answer = (
                    "Welcome to Twiggy Genie! "
                    "I can help you find restaurants, "
                    "browse menus and order food."
                )

            st.session_state.messages.append({
                "role": "assistant",
                "content": answer
            })

            st.rerun()

        except Exception as error:

            show_full_error(error)


# ==========================================
# PAGE 2: RESTAURANTS AND MENU
# ==========================================

elif page == "🍽️ Restaurants":

    st.subheader("🍽️ Find Restaurants")

    city = st.text_input(
        "Enter City",
        value="Bengaluru",
        key="restaurant_city"
    )

    if st.button(
        "🔍 Search Restaurants",
        use_container_width=True
    ):

        try:

            with st.spinner("Searching restaurants..."):

                result = call_tool(
                    "search_restaurants",
                    {"city": city}
                )

            st.session_state.restaurants = (
                result.get("restaurants", [])
                if isinstance(result, dict)
                else []
            )

            st.session_state.selected_restaurant = None
            st.session_state.menu_data = None

            st.success(
                f"Found {len(st.session_state.restaurants)} restaurants."
            )

        except Exception as error:

            show_full_error(error)

    # RESTAURANT LIST

    if st.session_state.restaurants:

        st.subheader("Available Restaurants")

        for index, restaurant in enumerate(
            st.session_state.restaurants
        ):

            restaurant_id = get_restaurant_id(restaurant)

            with st.container(border=True):

                col1, col2 = st.columns([4, 1])

                with col1:

                    st.subheader(
                        restaurant.get("name", "Restaurant")
                    )

                    st.write(
                        f"⭐ Rating: {restaurant.get('rating', 'N/A')}"
                    )

                    st.write(
                        f"Cuisine: {restaurant.get('cuisine', 'N/A')}"
                    )

                    st.write(
                        f"Price Band: {restaurant.get('price_band', 'N/A')}"
                    )

                with col2:

                    if st.button(
                        "🍽️ View Menu",
                        key=f"menu_{restaurant_id}_{index}",
                        use_container_width=True
                    ):

                        if not restaurant_id:

                            st.error("Restaurant ID is missing.")

                        else:

                            try:

                                with st.spinner("Loading menu..."):

                                    menu = call_tool(
                                        "get_menu",
                                        {
                                            "restaurant_id": str(
                                                restaurant_id
                                            )
                                        }
                                    )

                                st.session_state.selected_restaurant = str(
                                    restaurant_id
                                )

                                st.session_state.menu_data = menu

                                st.rerun()

                            except Exception as error:

                                show_full_error(error)

    else:

        st.info(
            "Search for restaurants to see available options."
        )

    # SELECTED RESTAURANT MENU

    if st.session_state.selected_restaurant is not None:

        st.divider()

        st.header("📋 Restaurant Menu")

        menu = st.session_state.menu_data

        if st.button("⬅️ Close Menu"):

            st.session_state.selected_restaurant = None
            st.session_state.menu_data = None

            st.rerun()

        if isinstance(menu, dict):

            restaurant_info = menu.get("restaurant", {})

            st.write(
                f"**Restaurant:** "
                f"{restaurant_info.get('name', 'Selected Restaurant')}"
            )

        dishes = get_dishes(menu)

        if dishes:

            st.write(f"Available dishes: {len(dishes)}")

            for index, dish in enumerate(dishes):

                with st.container(border=True):

                    col1, col2 = st.columns([4, 1])

                    with col1:

                        st.write(
                            f"**{dish.get('name', 'Dish')}**"
                        )

                        st.write(
                            f"Price: ₹{dish.get('price', 'N/A')}"
                        )

                        st.caption(
                            f"Diet: {dish.get('veg_type', 'N/A')}"
                        )

                        st.caption(
                            f"Allergens: {dish.get('allergens', [])}"
                        )

                    with col2:

                        dish_id = (
                            dish.get("id")
                            or dish.get("dish_id")
                        )

                        if st.button(
                            "➕ Add to Cart",
                            key=f"add_{dish_id}_{index}",
                            disabled=not dish_id
                        ):

                            try:

                                with st.spinner("Adding item to cart..."):

                                    result = call_tool(
                                        "add_to_cart",
                                        {
                                            "dish_id": str(dish_id),
                                            "quantity": 1
                                        }
                                    )

                                st.success("Item added successfully!")
                                st.json(result)

                                st.session_state.cart_data = None

                            except Exception as error:

                                show_full_error(error)


# ==========================================
# PAGE 3: CART AND ORDER
# ==========================================

elif page == "🛒 Cart & Order":

    st.subheader("🛒 Your Cart")

    if st.button(
        "🔄 Refresh Cart",
        use_container_width=True
    ):

        try:

            with st.spinner("Loading cart..."):

                st.session_state.cart_data = call_tool(
                    "view_cart"
                )

        except Exception as error:

            show_full_error(error)

    cart = st.session_state.cart_data

    if cart is None:

        st.info(
            "Click Refresh Cart to load your cart."
        )

    elif isinstance(cart, dict):

        items = cart.get("items", [])

        if items:

            for item in items:

                st.write(
                    f"**{item.get('name', 'Dish')}** "
                    f"× {item.get('quantity', 0)}"
                )

                st.write(
                    f"Subtotal: ₹{item.get('subtotal', 0)}"
                )

            st.metric(
                "Total Amount",
                f"₹{cart.get('total', 0)}"
            )

            st.divider()

            if st.button(
                "🗑️ Clear Cart",
                type="secondary",
                use_container_width=True
            ):

                try:

                    with st.spinner("Clearing your cart..."):

                        result = call_tool("clear_cart")

                        st.session_state.cart_data = call_tool(
                            "view_cart"
                        )

                        st.session_state.preview = None
                        st.session_state.confirmation_id = None

                    st.success(
                        result.get(
                            "message",
                            "Cart cleared successfully!"
                        )
                    )

                    st.info(
                        f"Items removed: {result.get('items_removed', 0)}"
                    )

                    st.rerun()

                except Exception as error:

                    show_full_error(error)

        else:

            st.info("Your cart is empty.")

        # ORDER PREVIEW

        if items and st.button(
            "📋 Preview Order",
            use_container_width=True
        ):

            try:

                with st.spinner("Preparing order preview..."):

                    preview = call_tool("preview_order")

                st.session_state.preview = preview

                st.session_state.confirmation_id = (
                    preview.get("confirmation_id")
                )

                st.rerun()

            except Exception as error:

                show_full_error(error)

    # ORDER CONFIRMATION

    if st.session_state.preview:

        st.divider()

        st.subheader("📋 Order Preview")

        st.json(st.session_state.preview)

        st.warning(
            "Check the order details before confirming."
        )

        if st.button(
            "✅ Confirm and Place Order",
            use_container_width=True
        ):

            try:

                confirmation_id = (
                    st.session_state.confirmation_id
                )

                if not confirmation_id:

                    st.error("Confirmation ID is missing.")

                else:

                    with st.spinner("Placing your order..."):

                        result = call_tool(
                            "place_order",
                            {
                                "confirmation_id": confirmation_id
                            }
                        )

                    st.session_state.order_id = result.get("order_id")

                    st.session_state.preview = None
                    st.session_state.confirmation_id = None
                    st.session_state.cart_data = None

                    st.success("🎉 Order placed successfully!")

                    st.json(result)

                    st.info(
                        f"Your Order ID is: "
                        f"{st.session_state.order_id}"
                    )

            except Exception as error:

                show_full_error(error)


# ==========================================
# PAGE 4: TRACK AND CANCEL ORDER
# ==========================================

elif page == "📦 Track Order":

    st.subheader("📦 Track Your Order")

    default_order = int(
        st.session_state.order_id or 1
    )

    order_id = st.number_input(
        "Order ID",
        min_value=1,
        value=default_order,
        step=1
    )

    if st.button(
        "🔍 Track Order",
        use_container_width=True
    ):

        try:

            with st.spinner("Checking order status..."):

                result = call_tool(
                    "track_order",
                    {"order_id": int(order_id)}
                )

            st.success("Order details retrieved!")
            st.json(result)

        except Exception as error:

            show_full_error(error)

    st.divider()

    st.subheader("Cancel Order")

    if st.button(
        "❌ Cancel Order",
        use_container_width=True
    ):

        try:

            result = call_tool(
                "cancel_order",
                {"order_id": int(order_id)}
            )

            st.success("Cancellation request completed.")
            st.json(result)

        except Exception as error:

            show_full_error(error)


# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "Twiggy Genie | Food ordering through MCP"
)
