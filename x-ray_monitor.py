import threading
import time
import serial
import serial.tools.list_ports
import subprocess
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Dict, Any, List

import vita_logger_v1 as vita_logger
from vita_radiation_monitoring_database import RadiationMonitoringDataBase

logger = vita_logger.Logger()


class AlarmState(Enum):
    NORMAL = 0      # Zone 1 - Background
    ELEVATED = 1    # Zone 2 - Caution
    HIGH = 2        # Zone 3 - Alert
    CRITICAL = 3    # Zone 4 - Danger (Triggers Shutdown)


class PicoSerialInterface:
    """Handles low-level Serial communication with the Raspberry Pi Pico OpenDosimeter."""

    def __init__(self, port_keyword: str = "Pico", baudrate: int = 115200, timeout: float = 1.0):
        self.port_keyword = port_keyword
        self.baudrate = baudrate
        self.timeout = timeout
        self.serial_conn: Optional[serial.Serial] = None
        self._lock = threading.Lock()

    def find_and_connect(self) -> bool:
        """Scans COM ports and connects to the Raspberry Pi Pico device."""
        with self._lock:
            ports = serial.tools.list_ports.comports()
            for port, desc, hwid in sorted(ports):
                if any(k in desc for k in ["Pico", "OpenDosimeter", "USB Serial"]):
                    try:
                        self.serial_conn = serial.Serial(
                            port, 
                            self.baudrate, 
                            bytesize=8, 
                            parity='N', 
                            stopbits=1, 
                            timeout=self.timeout
                        )
                        self.serial_conn.dtr = True
                        self.serial_conn.rts = True
                        self.serial_conn.reset_input_buffer()
                        self.serial_conn.reset_output_buffer()
                        
                        logger.info(f"[Pico Interface] Connected to Pico on port: {port}")
                        return True
                    except serial.SerialException as e:
                        logger.warning(f"[Pico Interface] Failed connecting to {port}: {e}")
                        self.serial_conn = None

            logger.error("[Pico Interface] No OpenDosimeter/Pico hardware found.")
            return False

    def is_connected(self) -> bool:
        with self._lock:
            return self.serial_conn is not None and self.serial_conn.is_open

    def send_poll_command(self) -> bool:
        """Sends the required 'P' command to request a telemetry frame from the Pico."""
        with self._lock:
            if self.serial_conn and self.serial_conn.is_open:
                try:
                    self.serial_conn.write(b'P\n')
                    self.serial_conn.flush()
                    return True
                except serial.SerialException as e:
                    logger.error(f"[Pico Interface] Failed to send 'P' poll command: {e}")
            return False

    def read_line(self) -> Optional[str]:
        """Reads a line of serial data from the Pico."""
        with self._lock:
            if not self.serial_conn or not self.serial_conn.is_open:
                return None
            try:
                line = self.serial_conn.readline()
                if line:
                    return line.decode('utf-8', errors='ignore').strip()
            except serial.SerialException as e:
                logger.warning(f"[Pico Interface] Read exception: {e}")
            return None

    def close(self):
        with self._lock:
            if self.serial_conn and self.serial_conn.is_open:
                try:
                    self.serial_conn.close()
                except Exception as e:
                    logger.warning(f"[Pico Interface] Exception on close: {e}")
            self.serial_conn = None


class RadiationMonitoring:
    """Manager supervising radiation polling, processing, alarm triggers, and database logging."""

    THRESHOLDS = {
        'NORMAL': 0.0,
        'ELEVATED': 2.0,
        'HIGH': 10.0,
        'CRITICAL': 25.0
    }

    def __init__(self, config_rpc):
        self.config_rpc = config_rpc
        self.db = RadiationMonitoringDataBase('/var/vita/Output/', 'radiation_monitoring.db')
        self.pico = PicoSerialInterface()
        
        # Concurrency & State Controls
        self._lock = threading.Lock()
        self.running = False
        self._rx_thread: Optional[threading.Thread] = None
        self._poll_thread: Optional[threading.Thread] = None

        # Radiation Metrics
        self.dose_rate_uSv_h = 0.0
        self.accumulated_dose_uSv = 0.0
        self.temperature_c = 0.0
        self.battery_percent = 0
        self.alarm_state = AlarmState.NORMAL
        
        # Time and Tracking
        self.session_start_time = datetime.now()
        self.last_update_time = datetime.now()
        self.daily_dose_uSv = 0.0
        self.weekly_dose_uSv = 0.0
        self.monthly_dose_uSv = 0.0
        self.daily_reset_date = datetime.now().date()
        self.weekly_reset_week = datetime.now().isocalendar()[1]
        self.monthly_reset_month = datetime.now().month

        self.xray_source_active = True
        self.shutdown_triggered = False

    def start(self):
        """Initializes connection and launches polling and reception threads."""
        if not self.pico.find_and_connect():
            logger.error("[RadiationMonitoring] Cannot start service without active Pico connection.")
            return

        self.running = True
        self.session_start_time = datetime.now()

        # Thread 1: Transmits 'P' poll command periodically
        self._poll_thread = threading.Thread(target=self._pico_polling_loop, daemon=True, name="PicoPoller")
        # Thread 2: Receives and processes inbound lines
        self._rx_thread = threading.Thread(target=self._pico_receive_loop, daemon=True, name="PicoReceiver")

        self._poll_thread.start()
        self._rx_thread.start()
        logger.info("[RadiationMonitoring] Monitoring daemon started successfully.")

    def _pico_polling_loop(self):
        """Dedicated thread sending 'P' command every 2 seconds to request Pico telemetry."""
        logger.info("[Poll Thread] Polling loop active.")
        while self.running:
            if self.pico.is_connected():
                sent = self.pico.send_poll_command()
                if not sent:
                    logger.warning("[Poll Thread] Could not transmit poll command. Retrying connection...")
                    self.pico.find_and_connect()
            else:
                logger.warning("[Poll Thread] Pico disconnected. Attempting reconnection...")
                self.pico.find_and_connect()

            time.sleep(2.0)

    def _pico_receive_loop(self):
        """Dedicated thread reading inbound line buffered data and executing downstream pipeline."""
        logger.info("[Receive Thread] Inbound line processor active.")
        while self.running:
            line = self.pico.read_line()
            if not line:
                time.sleep(0.1)
                continue

            logger.info(f"[RAW PICO DATA]: {line}")
            parsed = self._parse_pico_telemetry(line)
            
            if parsed:
                with self._lock:
                    self.dose_rate_uSv_h, self.accumulated_dose_uSv, self.battery_percent = parsed
                    self.last_update_time = datetime.now()

                self._evaluate_alarms()
                self._log_telemetry()
                self._manage_dose_resets()

    def _parse_pico_telemetry(self, line: str) -> Optional[tuple]:
        """Parses CSV metrics frame emitted by the OpenDosimeter Raspberry Pi Pico firmware."""
        try:
            if not line or line in ('P', 'END_OF_LOG', '>') or 'Time' in line or line.startswith(('[#]', '[!]', '**')):
                return None

            parts = [p.strip() for p in line.split(',')]
            if len(parts) == 5 and parts[0].replace('.', '', 1).isdigit():
                dose_rate = float(parts[0]) / 1000.0        # convert nSv/h -> µSv/h
                accumulated_dose = float(parts[1]) / 1000.0 # convert nSv -> µSv
                battery = int(parts[4])
                return dose_rate, accumulated_dose, battery

        except Exception as e:
            logger.error(f"[Parser Error] Failed parsing raw frame line '{line}': {e}")
            
        return None

    def _evaluate_alarms(self):
        """Evaluates thresholds against active dose rate and handles alarm transitions."""
        with self._lock:
            rate = self.dose_rate_uSv_h

            if rate >= self.THRESHOLDS['CRITICAL']:
                self.alarm_state = AlarmState.CRITICAL
                self._execute_critical_safety_shutdown()
            elif rate >= self.THRESHOLDS['HIGH']:
                self.alarm_state = AlarmState.HIGH
            elif rate >= self.THRESHOLDS['ELEVATED']:
                self.alarm_state = AlarmState.ELEVATED
            else:
                self.alarm_state = AlarmState.NORMAL

    def _execute_critical_safety_shutdown(self):
        """Emergency shutdown handler for X-ray hardware when radiation exceeds threshold."""
        logger.critical("[SAFETY ALARM] CRITICAL RADIATION THRESHOLD EXCEEDED!")
        
        if not self.shutdown_triggered:
            self.shutdown_triggered = True
            
            self.db.log_event(
                event_token='SHUTDOWN_TRIGGERED',
                description=f'Emergency shutdown: {self.dose_rate_uSv_h:.2f} µSv/h detected',
                dose_rate=self.dose_rate_uSv_h,
                accumulated_dose=self.accumulated_dose_uSv
            )

            try:
                subprocess.run(['xray_shutdown_script.sh'], check=True, timeout=5)
                self.xray_source_active = False
                logger.critical("[SAFETY] X-Ray source successfully powered down.")
            except Exception as e:
                logger.error(f"[SAFETY ERROR] Failed executing emergency hardware shutdown script: {e}")

    def _log_telemetry(self):
        """Logs reading frame directly to the SQLite database."""
        try:
            with self._lock:
                self.db.log_radiation_reading(
                    dose_rate=self.dose_rate_uSv_h,
                    accumulated_dose=self.accumulated_dose_uSv,
                    temperature=self.temperature_c,
                    battery_percent=self.battery_percent,
                    alarm_state=self.alarm_state.value
                )
        except Exception as e:
            logger.error(f"[Database Error] Telemetry insertion failed: {e}")

    def _manage_dose_resets(self):
        """Checks and rolls over accumulated metrics across day, week, and month boundaries."""
        now = datetime.now()
        with self._lock:
            if now.date() != self.daily_reset_date:
                self.daily_dose_uSv = 0.0
                self.daily_reset_date = now.date()
                logger.info(f"[Reset Engine] Daily dose counter reset for {now.date()}")

    # ============= Public API Methods =============

    def is_connected(self) -> bool:
        return self.running and self.pico.is_connected()

    def get_sensor_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'connected': self.is_connected(),
                'dose_rate': self.dose_rate_uSv_h,
                'accumulated_dose': self.accumulated_dose_uSv,
                'temperature': self.temperature_c,
                'battery': self.battery_percent,
                'alarm_state': self.alarm_state.name,
                'session_duration': str(datetime.now() - self.session_start_time)
            }

    def stop(self):
        """Gracefully halts threads and closes hardware interfaces."""
        logger.info("[RadiationMonitoring] Executing system stop sequence...")
        self.running = False

        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=2.0)

        if self._rx_thread and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=2.0)

        self.pico.close()
        logger.info("[RadiationMonitoring] System stopped cleanly.")