import time

try:
    import RPi.GPIO as GPIO  # type: ignore
    _GPIO_AVAILABLE = True
except ImportError:
    _GPIO_AVAILABLE = False

# Pin assignments (BCM numbering)
PIN_TRIGGER = 17   # input: active-low button / sensor
PIN_LED_PASS = 27  # output: green LED
PIN_LED_FAIL = 22  # output: red LED


class HardwareIO:
    def __init__(self):
        if _GPIO_AVAILABLE:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(PIN_TRIGGER, GPIO.IN, pull_up_down=GPIO.PUD_UP)
            GPIO.setup(PIN_LED_PASS, GPIO.OUT, initial=GPIO.LOW)
            GPIO.setup(PIN_LED_FAIL, GPIO.OUT, initial=GPIO.LOW)
        else:
            print("[HardwareIO] RPi.GPIO not available -- running in simulation mode.")

    def wait_for_trigger(self):
        if _GPIO_AVAILABLE:
            print("Waiting for trigger (press button on GPIO17)...")
            GPIO.wait_for_edge(PIN_TRIGGER, GPIO.FALLING)
            time.sleep(0.05)  # debounce
        else:
            input("Simulation: press Enter to trigger inspection... ")

    def show_result(self, passed: bool):
        status = "PASS" if passed else "FAIL"
        print(f"Result: {status}")
        if _GPIO_AVAILABLE:
            GPIO.output(PIN_LED_PASS, GPIO.HIGH if passed else GPIO.LOW)
            GPIO.output(PIN_LED_FAIL, GPIO.LOW if passed else GPIO.HIGH)
            time.sleep(2)
            GPIO.output(PIN_LED_PASS, GPIO.LOW)
            GPIO.output(PIN_LED_FAIL, GPIO.LOW)
        else:
            print(f"[HardwareIO] Simulated LED: {'GREEN (PASS)' if passed else 'RED (FAIL)'}")

    def cleanup(self):
        if _GPIO_AVAILABLE:
            GPIO.cleanup()
