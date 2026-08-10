# ☢️ X‑Ray Mon – OpenDosimeter Radiation Monitoring Daemon
A production‑ready Python service for real‑time radiation telemetry monitoring, dose accumulation, safety alarm management, and emergency X‑ray source shutdown. Designed specifically to interface with the OpenDosimeter open‑source hardware dosimeter—a low‑cost, battery‑powered personal X‑ray monitor built around a Raspberry Pi Pico with a LYSO crystal + SiPM scintillation sensor. This daemon transforms the OpenDosimeter into an automated safety‑critical system for research labs, medical facilities, and industrial environments requiring real‑time radiation supervision and interlock control.

# ✨ Key Features
📡 OpenDosimeter Integration – Dedicated, thread‑safe serial driver that polls the OpenDosimeter firmware (P command) to trigger high‑frequency telemetry streaming

⚡ Multithreaded Architecture – Decoupled poller and receiver loops prevent I/O blocking and race conditions, ensuring uninterrupted data acquisition

🚨 4‑Tier Safety Alarm Management – Automated escalation through NORMAL → ELEVATED → HIGH → CRITICAL states, with emergency trigger execution to disable X‑ray hardware when critical thresholds are exceeded

📊 Persistent Logging & Audit Trail – Direct SQLite logging (WAL mode compatible) tracking real‑time readings, daily/weekly/monthly dose accumulations, and emergency event triggers

🔗 Thread‑Safe Telemetry API – Locked status getters (get_sensor_status()) for seamless integration with IPC or Web UIs

🔔 Audible Alerts – Compatible with OpenDosimeter's built‑in buzzer for optional audible warnings when dose rate exceeds predefined limits

# 🛠️ Hardware Requirements
Component	Details
OpenDosimeter Device	Custom PCB with Raspberry Pi Pico + LYSO crystal + SiPM assembly
Host System	Linux (Debian, Ubuntu, or Raspberry Pi OS)
USB Connection	OpenDosimeter connected via USB to host
Power	OpenDosimeter battery‑powered (up to 20 hours per charge)
OpenDosimeter Specifications
Metric	Value
Cost	~$90 total component cost
Dimensions	73 mm × 42 mm × 23 mm (with case)
Accuracy	0.1 µSv/h to 1 mSv/h (±25% accuracy)
Battery Life	Up to 20 hours (<70 mA @ 3.7V, 1200 mAh)
Data Logging	10 hours of dose values stored on device

# 📋 Software Requirements
Requirement	Details
OS	Linux (Debian, Ubuntu, or Raspberry Pi OS)
Python	3.8+
Python Packages	pymysql, pyserial
Local Modules	vita_logger_v1.py, vita_radiation_monitoring_database.py

# 🚀 Getting Started
1. Clone the Repository
bash
git clone https://github.com/AdanH354/x-ray_mon.git
cd x-ray_mon
2. Install Python Dependencies
bash
pip install pymysql pyserial
3. Set Up Output Directory
bash
sudo mkdir -p /var/vita/Output/
sudo chown -R $USER:$USER /var/vita/Output/
4. Verify USB Permissions
Ensure your Linux user belongs to the dialout or tty group to access the Pico serial port:

bash
sudo usermod -aG dialout $USER
Log out and back in for group changes to take effect.

5. Basic Usage in Python
python
import time
from radiation_monitoring import RadiationMonitoring

# Initialize the monitoring daemon
monitor = RadiationMonitoring()

# Start polling the OpenDosimeter
monitor.start()

# Access real-time status
status = monitor.get_sensor_status()
print(f"Dose rate: {status['dose_rate']} µSv/h")

# 🔄 System Architecture

![Electronics](electronics.png)

# 📡 Communication Protocol
Commands Sent to OpenDosimeter
Command	Description
P\n	Poll trigger – initiates high‑frequency telemetry streaming
Data Received from OpenDosimeter
Real‑time radiation telemetry including:

Dose rate (µSv/h)

Accumulated dose (µSv)

Sensor status and health indicators

# 🛠️ Tech Stack
Component	Technology
Language	Python 3.8+
Serial Communication	PySerial
Database	SQLite (WAL mode)
Host Platform	Linux (Debian/Ubuntu/Raspberry Pi OS)
Target Hardware	OpenDosimeter (Raspberry Pi Pico)

# 🔗 Related Projects
OpenDosimeter – Open‑source hardware personal X‑ray dosimeter

OpenDosimeter Web Interface – Data visualization and logging portal

# 📄 Citation
If you use this project in your research, please cite the OpenDosimeter paper:

N. Ger, A. Ku, J. Lopez, N. R. Bennett, J. Wang, G. Ateka, E. Anyenda, M. Rosezky, P. Kilavi, A. S. Wang, & K. Shaker, "OpenDosimeter: Open hardware personal X‑ray dosimeter," Commun Eng 4, 207 (2025)

# ⚠️ Safety Disclaimer
This is a research‑grade monitoring tool; users assume full responsibility for verifying the accuracy and reliability of measurements. Always follow proper radiation safety protocols and consult qualified professionals when dealing with radiation exposure.