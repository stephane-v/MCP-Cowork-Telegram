"""Allow running as `python -m src`."""

import asyncio

from .server import main

asyncio.run(main())
