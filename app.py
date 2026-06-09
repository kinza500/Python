"""
app.py
======
GUI launcher. The application is GUI-based (Streamlit) - this script just
starts it, so you can run either:

    python app.py
or
    streamlit run streamlit_app.py

Both open the same web interface in your browser.
"""

import path_setup  # noqa: F401, E402

import subprocess
import sys
from pathlib import Path


def main():
    app = Path(__file__).resolve().parent / "streamlit_app.py"
    print("Starting the Card Dining Discount Finder GUI...")
    print("If your browser doesn't open automatically, visit the URL shown below.\n")
    try:
        subprocess.run(["streamlit", "run", str(app)], check=True)
    except FileNotFoundError:
        # streamlit not on PATH - fall back to `python -m streamlit`
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(app)], check=True)


if __name__ == "__main__":
    main()
