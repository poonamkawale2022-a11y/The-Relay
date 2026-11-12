"""Keep the test suite independent of the developer's local .env file.

The Relay loads .env at import time. A developer may leave the app configured
for the stand-in provider while running experiments, which must not change what
the tests exercise. These values are set before `app.main` is imported; because
`load_dotenv` does not override existing variables, they win. Tests that need a
provider key set it explicitly with monkeypatch.
"""

import os

os.environ["RELAY_PROVIDER"] = "groq"
os.environ["RELAY_STANDIN_ENABLED"] = "false"
os.environ["RELAY_ALLOW_STANDIN_FALLBACK"] = "false"
os.environ["RELAY_STANDIN_MODE"] = "normal"

# Prevent an accidental real provider call from a developer's .env key.
os.environ["GROQ_API_KEY"] = ""
