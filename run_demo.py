# VS Code ke Run button ke liye: bina Arduino ke demo mode mein ThermoBot Lite chalata hai.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv.append("--demo")

from ui_app import main

main()
