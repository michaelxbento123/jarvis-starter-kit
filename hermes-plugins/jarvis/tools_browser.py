"""Live browser control toolset — lets Jarvis open a real, visible browser
window, search/navigate/click/type on the user's behalf, and close it back
down again. Added per explicit user request: "I want it to have full
access to the internet so if i ask it to look something up it can open
google chrome and search it for me then close it down when i ask it to,"
with the user separately confirming full click/type/navigate control
(not just open-and-read) and a visible (not headless) window.

Every handler here is a thin pass-through to shared/clients/web_browser.py,
which does the actual agent-browser CLI work — this module is just schema
validation + JSON error shaping, same split as tools_insights.py.

Tool names are prefixed `jarvis_` rather than the more natural `web_*` —
verified live that Hermes silently namespaces built-in tools by name across
*all* toolsets regardless of enabled/disabled state, not just the ones
active in a given turn. A first version named `web_search` collided with
the built-in "web" toolset's own `web_search` tool (registration order
decided which one won — fragile), and reusing `browser_click`/`browser_type`/
`browser_press` would collide with the built-in "browser" toolset's tools
the same way even while that toolset is disabled. The `jarvis_` prefix
guarantees no collision with anything Hermes ships.
"""
from __future__ import annotations

import json

from shared.clients import web_browser

SCHEMAS = {
    "jarvis_web_search": {
        "name": "jarvis_web_search",
        "description": (
            "Search the web for something and open the results in a real, "
            "visible browser window. Use this when the user asks you to "
            "look something up, search for something, or find information "
            "online. After this, call jarvis_web_read to see the results so "
            "you can tell the user what you found. If the answer isn't "
            "directly there, call jarvis_web_links to get a clickable ref "
            "for the most relevant result, then jarvis_web_click it — that's "
            "faster and more reliable than searching again."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to search for."},
            },
            "required": ["query"],
        },
    },
    "jarvis_web_open": {
        "name": "jarvis_web_open",
        "description": (
            "Navigate the browser window to a specific URL. Use when the "
            "user names a specific site/URL to open, or after a "
            "jarvis_web_search when you already know exactly which URL to "
            "go to."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The URL to open."},
            },
            "required": ["url"],
        },
    },
    "jarvis_web_read": {
        "name": "jarvis_web_read",
        "description": (
            "Read the visible text of the current page in the browser "
            "window, so you can summarize it or pull specific information "
            "out of it for the user. Call this after jarvis_web_search or "
            "jarvis_web_open."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    "jarvis_web_links": {
        "name": "jarvis_web_links",
        "description": (
            "List the clickable links on the current page along with a "
            "stable ref for each one (e.g. \"@e79: Fox News - Breaking "
            "News\"). Call this before jarvis_web_click when you want to "
            "open one of the results from a search or listing page — pass "
            "the exact ref (e.g. \"@e79\") as jarvis_web_click's selector. "
            "This is far more reliable than guessing a selector from "
            "jarvis_web_read's plain text, and much faster than running a "
            "whole new search."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    "jarvis_web_click": {
        "name": "jarvis_web_click",
        "description": (
            "Click something on the current page — a link, button, or "
            "other element. Best used with a ref from jarvis_web_links "
            "(e.g. \"@e79\"), which is guaranteed to match. A plain-language "
            "description of visible text or a CSS selector also works but "
            "is more likely to fail to match."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "A ref from jarvis_web_links (e.g. \"@e79\"), or a CSS selector, or visible text.",
                },
            },
            "required": ["selector"],
        },
    },
    "jarvis_web_type": {
        "name": "jarvis_web_type",
        "description": (
            "Type text into a field on the current page (e.g. a search box "
            "or form field), clearing it first."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "CSS selector of the input field.",
                },
                "text": {"type": "string", "description": "Text to type into the field."},
            },
            "required": ["selector", "text"],
        },
    },
    "jarvis_web_press": {
        "name": "jarvis_web_press",
        "description": (
            "Press a keyboard key in the browser window — e.g. \"Enter\" to "
            "submit a form or search box after jarvis_web_type."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Key to press, e.g. \"Enter\", \"Tab\"."},
            },
            "required": ["key"],
        },
    },
    "jarvis_web_close": {
        "name": "jarvis_web_close",
        "description": (
            "Close the browser window. Call this when the user asks you to "
            "close it, or when you're done looking something up and there's "
            "no reason to keep the window open."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}


def _error(msg: str) -> str:
    return json.dumps({"error": msg})


def jarvis_web_search(args: dict, **kwargs) -> str:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return _error("query must be a non-empty string.")
    try:
        web_browser.search(query)
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "opened", "query": query})


def jarvis_web_open(args: dict, **kwargs) -> str:
    url = args.get("url")
    if not isinstance(url, str) or not url.strip():
        return _error("url must be a non-empty string.")
    try:
        web_browser.open_url(url)
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "opened", "url": url})


def jarvis_web_read(args: dict, **kwargs) -> str:
    try:
        text = web_browser.read_page()
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "ok", "text": text})


def jarvis_web_links(args: dict, **kwargs) -> str:
    try:
        text = web_browser.list_links()
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "ok", "links": text})


def jarvis_web_click(args: dict, **kwargs) -> str:
    selector = args.get("selector")
    if not isinstance(selector, str) or not selector.strip():
        return _error("selector must be a non-empty string.")
    try:
        web_browser.click(selector)
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "clicked", "selector": selector})


def jarvis_web_type(args: dict, **kwargs) -> str:
    selector = args.get("selector")
    text = args.get("text")
    if not isinstance(selector, str) or not selector.strip():
        return _error("selector must be a non-empty string.")
    if not isinstance(text, str):
        return _error("text must be a string.")
    try:
        web_browser.type_text(selector, text)
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "typed", "selector": selector})


def jarvis_web_press(args: dict, **kwargs) -> str:
    key = args.get("key")
    if not isinstance(key, str) or not key.strip():
        return _error("key must be a non-empty string.")
    try:
        web_browser.press_key(key)
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "pressed", "key": key})


def jarvis_web_close(args: dict, **kwargs) -> str:
    try:
        web_browser.close()
    except web_browser.BrowserError as e:
        return _error(str(e))
    return json.dumps({"status": "closed"})


HANDLERS = {
    "jarvis_web_search": jarvis_web_search,
    "jarvis_web_open": jarvis_web_open,
    "jarvis_web_read": jarvis_web_read,
    "jarvis_web_links": jarvis_web_links,
    "jarvis_web_click": jarvis_web_click,
    "jarvis_web_type": jarvis_web_type,
    "jarvis_web_press": jarvis_web_press,
    "jarvis_web_close": jarvis_web_close,
}
