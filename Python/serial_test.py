import serial
import time

PORT = "COM10"
BAUD_RATE = 9600

arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)

time.sleep(2)

print("Connected to Arduino")

start_time = time.time()
led_on_sent = False
led_off_sent = False

try:
    while time.time() - start_time < 12:

        line = arduino.readline().decode(
            "utf-8", errors="ignore"
        ).strip()

        if line:
            print("Arduino:", line)

        elapsed = time.time() - start_time

        if elapsed >= 3 and not led_on_sent:
            arduino.write(b"LED,ON\n")
            print("Python: LED ON command sent")
            led_on_sent = True

        if elapsed >= 7 and not led_off_sent:
            arduino.write(b"LED,OFF\n")
            print("Python: LED OFF command sent")
            led_off_sent = True

finally:
    arduino.close()
    print("Connection closed")
