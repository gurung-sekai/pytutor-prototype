"""Development entry point: ``python run.py`` then open http://127.0.0.1:5000."""

import logging
import os

from dotenv import load_dotenv

load_dotenv()  # read .env before settings are built

from pytutor import create_app  # noqa: E402

logging.basicConfig(level=os.getenv("PYTUTOR_LOG_LEVEL", "INFO"))
app = create_app()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5000")))
