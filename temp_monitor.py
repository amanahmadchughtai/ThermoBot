"""
ThermoBot 3.0 - AI voice-assisted temperature monitoring (laptop application)

Run:        py -3.12 temp_monitor.py
Test only:  py -3.12 temp_monitor.py --demo        (fake data, no Arduino needed)
Install:    py -3.12 -m pip install pyserial SpeechRecognition pyaudio

The Arduino sends one line per second:   T:24.3,A:0,L:40.0     (temperature, alarm, limit)
Everything is saved automatically in   C:\\Users\\<you>\\.thermobot_lite\\thermobot.db
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    from ui_app import main
    main()
