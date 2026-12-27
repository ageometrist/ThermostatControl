import os
import json
import time
import pytz
import datetime
import numpy as np
import sys
import tkinter as tk
from tkinter import ttk
from DeviceControl import Read_Sensors, TurnPelletStoveOn, initialize_Sensors, GetTrueTemperature
import Schedule

def __main__():
    # Initialize hardware and application state.
    bus, address, calibration_params, gpio = initialize_Sensors()

    # create a variable to control the while loop
    running = True
    window_open = True
    timeTurnedOn: datetime.datetime = None

    # initialize to 60 minutes ago so it can turn on immediately
    timeTurnedOff: datetime.datetime = datetime.datetime.now() - datetime.timedelta(minutes=60)
    hopper_timer_file = 'pellet_hopper_timer.json'
    clean_timer_file = 'pellet_clean_timer.json'
    clean_capacity_seconds = 100 * 60 * 60
    if __debug__:
        hopper_capacity_seconds = 1 * 60  # 5 minutes for testing
    else:
        hopper_capacity_seconds = 22 * 60 * 60

    if os.path.isfile(hopper_timer_file):
        try:
            with open(hopper_timer_file, 'r') as timer_file:
                hopper_on_seconds = max(0.0, float(json.load(timer_file).get('on_seconds', 0)))
        except (json.JSONDecodeError, OSError, AttributeError, ValueError, TypeError):
            hopper_on_seconds = 0.0
    else:
        hopper_on_seconds = 0.0

    if os.path.isfile(clean_timer_file):
        try:
            with open(clean_timer_file, 'r') as timer_file:
                clean_on_seconds = max(0.0, float(json.load(timer_file).get('on_seconds', 0)))
        except (json.JSONDecodeError, OSError, AttributeError, ValueError, TypeError):
            clean_on_seconds = 0.0
    else:
        clean_on_seconds = 0.0

    def save_hopper_timer():
        temporary_file = hopper_timer_file + '.tmp'
        with open(temporary_file, 'w') as timer_file:
            json.dump({'on_seconds': hopper_on_seconds}, timer_file)
        os.replace(temporary_file, hopper_timer_file)

    def save_clean_timer():
        temporary_file = clean_timer_file + '.tmp'
        with open(temporary_file, 'w') as timer_file:
            json.dump({'on_seconds': clean_on_seconds}, timer_file)
        os.replace(temporary_file, clean_timer_file)

    # Create the main window and divide it into left and right frames.
    root = tk.Tk()
    root.title("Thermostat")
    root.overrideredirect(True)
    root.update_idletasks()
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    root.geometry("{}x{}+0+0".format(screen_width, screen_height))
    root.attributes("-fullscreen", True)
    root.after_idle(lambda: root.geometry("{}x{}+0+0".format(screen_width, screen_height)))
    root.configure(bg="black")
    root.grid_rowconfigure(0, weight=1)
    root.grid_columnconfigure(0, weight=1)
    root.grid_columnconfigure(1, weight=1)

    left_frame = tk.Frame(root, bg="black")
    left_frame.grid(row=0, column=0, sticky="nsew")
    left_frame.grid_rowconfigure(0, weight=1)
    left_frame.grid_rowconfigure(1, weight=0)
    left_frame.grid_columnconfigure(0, weight=1)
    right_frame = tk.Frame(root, bg="black")
    right_frame.grid(row=0, column=1, sticky="nsew")
    right_frame.grid_rowconfigure(0, weight=1)
    right_frame.grid_columnconfigure(0, weight=1)

    left_content = tk.Frame(left_frame, bg="black")
    left_content.grid(row=0, column=0)
    right_content = tk.Frame(right_frame, bg="black")
    right_content.grid(row=0, column=0)

    # Left frame: display the current temperature and target temperature.
    current_title_label = tk.Label(
        left_content,
        text="Current",
        font=("Arial", 32),
        bg="black",
        fg="white",
        padx=20,
        pady=20,
    )

    temperature_label = tk.Label(
        left_content,
        text="--.-",
        font=("Arial", 100),
        bg="black",
        fg="white",
        padx=20,
        pady=20,
    )

    stove_label = tk.Label(
        left_content,
        text="Unknown",
        font=("Arial", 80),
        bg="red",
        fg="white",
        padx=20,
        pady=10,
    )

    target_title_label = tk.Label(
        left_content,
        text="Target",
        font=("Arial", 32),
        bg="black",
        fg="white",
        padx=20,
        pady=10,
    )

    target_label = tk.Label(
        left_content,
        text="--.-",
        font=("Arial", 100),
        bg="black",
        fg="white",
        padx=20,
        pady=10,
    )

    hopper_title_label = tk.Label(
        right_content,
        text="Pellet Hopper Remaining",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    hopper_progress = ttk.Progressbar(
        right_content,
        orient="horizontal",
        length=400,
        maximum=100,
        mode="determinate",
    )

    hopper_status_label = tk.Label(
        right_content,
        text="100%",
        font=("Arial", 32),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    hopper_reset_button = tk.Button(
        right_content,
        text="Hopper Refilled - Reset",
        font=("Arial", 24),
        bg="black",
        fg="white",
        activebackground="black",
        activeforeground="white",
        padx=20,
        pady=5,
    )

    clean_title_label = tk.Label(
        right_content,
        text="Time Until Stove Cleaning",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    clean_progress = ttk.Progressbar(
        right_content,
        orient="horizontal",
        length=400,
        maximum=100,
        mode="determinate",
    )

    clean_status_label = tk.Label(
        right_content,
        text="100%",
        font=("Arial", 32),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    clean_reset_button = tk.Button(
        right_content,
        text="Stove Cleaned - Reset",
        font=("Arial", 24),
        bg="black",
        fg="white",
        activebackground="black",
        activeforeground="white",
        padx=20,
        pady=5,
    )

    # Right frame: display stove state, elapsed timers, and running control.
    timer_titles_frame = tk.Frame(right_content, bg="black")
    timer_values_frame = tk.Frame(right_content, bg="black")

    time_on_title_label = tk.Label(
        timer_titles_frame,
        text="Time since on",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    time_on_label = tk.Label(
        timer_values_frame,
        text="--.- hours",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    time_off_title_label = tk.Label(
        timer_titles_frame,
        text="Time since off",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    time_off_label = tk.Label(
        timer_values_frame,
        text="--.- hours",
        font=("Arial", 26),
        bg="black",
        fg="white",
        padx=20,
        pady=5,
    )

    running_button = tk.Button(
        right_content,
        text="Running: On",
        font=("Arial", 48),
        bg="green",
        fg="black",
        activebackground="black",
        activeforeground="white",
        padx=20,
        pady=10,
    )

    close_button = tk.Button(
        left_frame,
        text="Close",
        font=("Arial", 16),
        bg="black",
        fg="white",
        activebackground="black",
        activeforeground="white",
        padx=20,
        pady=5,
    )

    # Pack the left and right content groups into their frames.
    current_title_label.pack(pady=10)
    temperature_label.pack(pady=10)
    target_title_label.pack(pady=10)
    target_label.pack(pady=10)
    stove_label.pack(pady=10)
    timer_titles_frame.pack(pady=(10, 0))
    time_on_title_label.pack(side="left", padx=15)
    time_off_title_label.pack(side="left", padx=15)
    timer_values_frame.pack(pady=(0, 10))
    time_on_label.pack(side="left", padx=15)
    time_off_label.pack(side="left", padx=15)
    hopper_title_label.pack(pady=(10, 5))
    hopper_progress.pack(pady=5)
    hopper_status_label.pack(pady=5)
    hopper_reset_button.pack(pady=5)
    clean_title_label.pack(pady=(10, 5))
    clean_progress.pack(pady=5)
    clean_status_label.pack(pady=5)
    clean_reset_button.pack(pady=5)

    # Toggle thermostat control on/off; pausing also turns the stove off.
    def toggle_running():
        nonlocal running, pellletStoveState, timeTurnedOff
        running = not running
        running_button.config(
            text="Running: {}".format("On" if running else "Off"),
            bg="green" if running else "red",
            activebackground="green" if running else "red",
            fg="black",
            activeforeground="black",
        )
        if not running:
            pellletStoveState = TurnPelletStoveOn(gpio, False)
            timeTurnedOff = datetime.datetime.now()
            stove_label.config(text="Off", bg="red", fg="black")

    running_button.config(command=toggle_running)
    running_button.pack(pady=10)

    def update_hopper_progress():
        remaining_fraction = 1.0 - (hopper_on_seconds / hopper_capacity_seconds)
        remaining_percent = max(0.0, min(100.0, remaining_fraction * 100.0))
        hopper_progress['value'] = remaining_percent
        hopper_status_label.config(
            text="{:.0f}%".format(remaining_percent),
            fg="red" if remaining_percent == 0 else "white",
        )

    def update_clean_progress():
        remaining_fraction = 1.0 - (clean_on_seconds / clean_capacity_seconds)
        remaining_percent = max(0.0, min(100.0, remaining_fraction * 100.0))
        clean_progress['value'] = remaining_percent
        clean_status_label.config(
            text="{:.0f}%".format(remaining_percent),
            fg="red" if remaining_percent == 0 else "white",
        )

    def add_hopper_on_time(seconds):
        nonlocal hopper_on_seconds, clean_on_seconds
        hopper_on_seconds = min(hopper_capacity_seconds, hopper_on_seconds + seconds)
        clean_on_seconds = min(clean_capacity_seconds, clean_on_seconds + seconds)
        save_hopper_timer()
        save_clean_timer()
        update_hopper_progress()
        update_clean_progress()

    def reset_hopper_timer():
        nonlocal hopper_on_seconds
        hopper_on_seconds = 0.0
        save_hopper_timer()
        update_hopper_progress()

    def reset_clean_timer():
        nonlocal clean_on_seconds
        clean_on_seconds = 0.0
        save_clean_timer()
        update_clean_progress()

    hopper_reset_button.config(command=reset_hopper_timer)
    clean_reset_button.config(command=reset_clean_timer)
    update_hopper_progress()
    update_clean_progress()

    # Refresh temperature and stove-state labels.
    def update_status(temperature, target_temperature, stove_state):
        def fixed_one_decimal(value):
            return "{:.1f}".format(float(value))

        temperature_label.config(text=fixed_one_decimal(temperature))
        if target_temperature is None:
            target_label.config(text="--.-")
        else:
            target_label.config(text=fixed_one_decimal(target_temperature))
        stove_label.config(
            text="{}".format("On" if stove_state else "Off"),
            bg="black" if stove_state else "red",
            fg="white" if stove_state else "black",
        )

    # Refresh elapsed time since the stove was turned on or off.
    def update_duration_labels():
        now = datetime.datetime.now()
        if timeTurnedOn is None:
            time_on_label.config(text="--.- hours")
        else:
            hours_on = (now - timeTurnedOn).total_seconds() / 3600.0
            time_on_label.config(text="{:.1f} hours".format(hours_on))

        if timeTurnedOff is None:
            time_off_label.config(text="--.- hours")
        else:
            hours_off = (now - timeTurnedOff).total_seconds() / 3600.0
            time_off_label.config(text="{:.1f} hours".format(hours_off))

    # Handle window shutdown and keep the GUI loop stopped.
    def on_close():
        nonlocal running, window_open
        running = False
        window_open = False
        try:
            root.destroy()
        except tk.TclError:
            pass

    close_button.config(command=on_close)
    close_button.grid(row=1, column=0, pady=(5, 20))
    root.bind("<Escape>", lambda event: on_close())

    # Process pending Tkinter events and refresh elapsed-time labels.
    def update_gui():
        try:
            root.update()
            update_duration_labels()
        except tk.TclError:
            on_close()

    # Sleep without freezing the GUI or its window/button updates.
    def sleep_with_gui(seconds):
        end_time = time.monotonic() + seconds
        while window_open and time.monotonic() < end_time:
            update_gui()
            time.sleep(min(0.1, max(0, end_time - time.monotonic())))

    root.protocol("WM_DELETE_WINDOW", on_close)
    update_gui()

    # Open the text log and JSON log configuration used by the application.
    # Check if the file exists before opening it in 'a' mode (append mode)
    file_exists = os.path.isfile('sensor_readings_bme280.txt')
    file = open('sensor_readings_bme280.txt', 'a')

    # Write the header to the file if the file does not exist
    if not file_exists:
        file.write('Time and Date, temperature (ºC), temperature (ºF), humidity (%), pressure (hPa)\n')

    json_log_file = 'thermostat_readings.json'

    # Append one timestamped temperature/state record to the JSON log atomically.
    def append_json_reading(reading_timestamp, temperature, stove_state):
        if isinstance(reading_timestamp, datetime.datetime):
            timestamp = reading_timestamp.isoformat()
        else:
            timestamp = str(reading_timestamp)

        if os.path.isfile(json_log_file):
            with open(json_log_file, 'r') as log_file:
                readings = json.load(log_file)
            if not isinstance(readings, list):
                raise ValueError("{} must contain a JSON list".format(json_log_file))
        else:
            readings = []

        readings.append({
            "timestamp": timestamp,
            "trueTemperature": float(temperature),
            "pelletStoveState": bool(stove_state),
        })

        temporary_file = json_log_file + '.tmp'
        with open(temporary_file, 'w') as log_file:
            json.dump(readings, log_file, indent=2)
        os.replace(temporary_file, json_log_file)
    
    # Initialize sensor smoothing and thermostat state.
    lastTemps = np.full(10, np.nan)
    trueTemperature = 0
    pellletStoveState = False

    currentSchedule = Schedule.Schedule()

    # Collect startup readings to initialize the temperature smoothing array.
    # take initial readings to fill the lastTemps array
    for i in range(10):
        temperature_celsius, humidity, pressure, timestamp_tz, temperature_fahrenheit = Read_Sensors(bus, address, calibration_params)
        lastTemps, trueTemperature = GetTrueTemperature(temperature_fahrenheit, lastTemps)
        update_status(trueTemperature, None, pellletStoveState)
        sleep_with_gui(2)
        if not window_open:
            file.close()
            return

    # initially turn off pellet stove
    pellletStoveState = TurnPelletStoveOn(gpio, False)

    # set up a simple schedule with the same schedule every day
    for day in range(7):
        currentSchedule.add_schedule(day, datetime.time(0, 0), datetime.time(4, 0), 61.0) 
        currentSchedule.add_schedule(day, datetime.time(4, 0), datetime.time(11, 0), 69.0)
        currentSchedule.add_schedule(day, datetime.time(11, 0), datetime.time(16, 0), 68.0) 
        currentSchedule.add_schedule(day, datetime.time(16, 0), datetime.time(18, 0), 70.0)
        currentSchedule.add_schedule(day, datetime.time(18, 0), datetime.time(23, 59), 61.0)

    targetTemp = currentSchedule.get_target_temperature(datetime.datetime.now())
    update_status(trueTemperature, targetTemp, pellletStoveState)
    
    # Main sensor/control loop.
    while window_open:
        try:
            # Read sensors and smooth the temperature reading.
            temperature_celsius, humidity, pressure, timestamp_tz, temperature_fahrenheit = Read_Sensors(bus, address, calibration_params)
            
            lastTemps, trueTemperature = GetTrueTemperature(temperature_fahrenheit, lastTemps)

            currentTime = datetime.datetime.now()

            targetTemp = currentSchedule.get_target_temperature(currentTime)
            update_status(trueTemperature, targetTemp, pellletStoveState)
            update_gui()

            # Paused mode continues temperature updates but keeps the stove off.
            if not running:
                if pellletStoveState:
                    timeTurnedOff = datetime.datetime.now()
                pellletStoveState = TurnPelletStoveOn(gpio, False)
                update_status(trueTemperature, targetTemp, pellletStoveState)
                append_json_reading(timestamp_tz, trueTemperature, pellletStoveState)
                sleep_with_gui(60)
                continue

            # Calculate elapsed run times used by stove hysteresis delays.
            if timeTurnedOff is not None:
                timeSinceOff = (datetime.datetime.now() - timeTurnedOff).total_seconds()
            else:
                timeSinceOff = None

            if timeTurnedOn is not None:
                timeSinceOn = (datetime.datetime.now() - timeTurnedOn).total_seconds()
            else:
                timeSinceOn = None

            # Apply thermostat thresholds and minimum on/off delays.
            # within the target range, do nothing
            if targetTemp - 2 <= trueTemperature <= targetTemp + 2:
                pass

            # above target temp, turn off pellet stove
            elif trueTemperature > targetTemp + 2 and pellletStoveState == True:
                if timeSinceOn is None or timeSinceOn >= 90*60:  # 90 minute delay after turning on
                    timeTurnedOff = datetime.datetime.now()
                    pellletStoveState = TurnPelletStoveOn(gpio, False)
                    update_status(trueTemperature, targetTemp, pellletStoveState)
            
            # below target temp, turn on pellet stove
            elif trueTemperature < targetTemp - 2 and pellletStoveState == False:
                if timeSinceOff is None or timeSinceOff >= 60*60:  # 60 minute delay after turning off
                    timeTurnedOn = datetime.datetime.now()
                    pellletStoveState = TurnPelletStoveOn(gpio, True)
                    update_status(trueTemperature, targetTemp, pellletStoveState)

            # if trueTemperature < targetTemp - 2:
            #     if pellletStoveState == False:
            #         if timeSinceOff is None or timeSinceOff >= 60*60:  # 60 minute delay after turning off
            #             timeTurnedOn = datetime.datetime.now()
            #             pellletStoveState = TurnPelletStoveOn(gpio, True)
                
            # elif trueTemperature > targetTemp + 2:
            #     if pellletStoveState == True:
            #         if timeSinceOn is None or timeSinceOn >= 90*60:  # 90 minute delay after turning on
            #             timeTurnedOff = datetime.datetime.now()
            #             pellletStoveState = TurnPelletStoveOn(gpio, False)
            
            # Print readings and persist the timestamped JSON record.
            print(timestamp_tz.strftime('%H:%M:%S %d/%m/%Y') + " Temp={0:0.1f}ºC, Temp={1:0.1f}ºF, Humidity={2:0.1f}%, Pressure={3:0.2f}hPa".format(temperature_celsius, temperature_fahrenheit, humidity, pressure))
            print("Target Temperature: {:.1f}ºF".format(targetTemp))
            print("True Temperature (smoothed): {:.1f}ºF".format(trueTemperature))
            print('Pellet Stove State = ' + str(pellletStoveState))
            if timeSinceOn is not None:
                print("Time since turned on: " + str(timeSinceOn / 60.0) + " minutes")
            if timeSinceOff is not None:
                print("Time since turned off: " + str(timeSinceOff / 60.0) + " minutes")

            append_json_reading(timestamp_tz, trueTemperature, pellletStoveState)

            if __debug__:
                # Save time, date, temperature, humidity, and pressure in .txt file
                file.write(timestamp_tz.strftime('%H:%M:%S %d/%m/%Y') + ', {:.2f}, {:.2f}, {:.2f}, {:.2f}\n'.format(temperature_celsius, temperature_fahrenheit, humidity, pressure))
                timeTurnedOn = datetime.datetime.now()
                pellletStoveState = TurnPelletStoveOn(gpio, True)
                update_status(trueTemperature, targetTemp, pellletStoveState)
                append_json_reading(datetime.datetime.now(), trueTemperature, pellletStoveState)
                add_hopper_on_time(3)
                sleep_with_gui(3)
                timeTurnedOff = datetime.datetime.now()
                pellletStoveState = TurnPelletStoveOn(gpio, False)
                update_status(trueTemperature, targetTemp, pellletStoveState)
                append_json_reading(datetime.datetime.now(), trueTemperature, pellletStoveState)
                sleep_with_gui(3)
            else:
                if pellletStoveState:
                    add_hopper_on_time(60)
                sleep_with_gui(60)  # wait for 1 minute before next reading

        # Stop cleanly on interrupt or report unexpected loop failures.
        except KeyboardInterrupt:
            print('Program stopped')
            window_open = False
            file.close()
        except Exception as e:
            print('An unexpected error occurred:', str(e))
            window_open = False
            file.close()

    if not file.closed:
        file.close()

if __name__ == "__main__":
    __main__()
