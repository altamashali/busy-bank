"""Start Busy Bank locally: python run.py, then open http://localhost:5050"""

import os
from pathlib import Path

from dotenv import load_dotenv

from busybank import create_app

load_dotenv(Path(__file__).parent / ".env")
app = create_app()

if __name__ == "__main__":
    # Port 5000 is used by AirPlay on macOS, so the default is 5050.
    # The server restarts when Python files change. The in-browser debugger
    # stays off because it can run arbitrary code.
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", 5050)),
        use_reloader=True,
        use_debugger=False,
    )
