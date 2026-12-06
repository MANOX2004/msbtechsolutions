# MSB Tech Solutions (Python + pywebview) - Phase 1
1. Python 3.11+  ->  pip install -r requirements.txt   (Windows: Edge WebView2 runtime needed - usually pre-installed)
2. Put arduino-cli.exe in ./bin  and run:  arduino-cli core install esp32:esp32 arduino:avr   (ESP32 needs the extra URL in arduino-cli config)
3. Put CH340 / CP210x / FTDI installers (.exe) into ./drivers  (the "Install Drivers" button runs them)
4. Firebase: enable Email/Password auth, create Firestore, paste firestore.rules, create the admin user.
5. python main.py
EXE: pip install pyinstaller && pyinstaller --noconsole --add-data "web;web" --add-data "bin;bin" --add-data "drivers;drivers" main.py
