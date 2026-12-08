import os

DEFAULT_MODEL_NAME = "gemini-4-hydrogen"
AGENT_PORT = os.environ.get("AGENT_PORT", "8000")
AGENT_URL = os.environ.get("AGENT_URL", f"http://127.0.0.1:{AGENT_PORT}")
SUPPORTED_CONTENT_TYPES = ["text", "text/plain"]
