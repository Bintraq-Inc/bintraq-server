import serial
import requests
import time

SERIAL_PORT = 'COM3'
BAUD_RATE = 9600
DJANGO_API_URL = 'http://127.0.0.1:8000/receive_bin_status/'

# Track last time a report was sent
last_sent_time = 0
send_interval = 10 * 60  # 10 minutes in seconds

# Setup serial connection
try:
    arduino = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=2)
    print(f"Connected to Arduino on {SERIAL_PORT}")
except Exception as e:
    print("Failed to connect to Arduino:", e)
    exit()

while True:
    try:
        line = arduino.readline().decode('utf-8').strip()
        print("Raw line from Arduino:", repr(line))

        if line.startswith("Distance:"):
            print("Received:", line)
            try:
                distance_str = line.split(":")[1].replace("cm", "").strip()
                distance = float(distance_str)
            except Exception as parse_err:
                print("Could not parse distance:", parse_err)
                continue

            # Determine status
            if distance <= 10:
                status = "FULL"
            elif distance <= 20:
                status = "HALF"
            else:
                status = "EMPTY"

            current_time = time.time()

            # Send only if status is HALF or FULL, and 10 minutes passed
            if status in ("FULL", "HALF"):
                if current_time - last_sent_time >= send_interval:
                    data = {
                        'location': 'Gayaza Town',
                        'distance': distance,
                        'status': status
                    }
                    try:
                        response = requests.post(DJANGO_API_URL, json=data)
                        print("Sent to Django:", response.status_code, response.text)
                        last_sent_time = current_time  # update time only if successful
                    except Exception as req_err:
                        print("Failed to send to Django:", req_err)
                else:
                    print(f"Waiting until 10 minutes pass before sending again. ({int(current_time - last_sent_time)}s elapsed)")
            else:
                print("Status is EMPTY, not sending data.")

        time.sleep(1)

    except Exception as e:
        print("Error:", e)
