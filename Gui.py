import os
import json
import time
import pytz
import datetime
import numpy as np
import sys
import tkinter as tk
from DeviceControl import Read_Sensors, TurnPelletStoveOn, initialize_Sensors, GetTrueTemperature
import Schedule

def __main__():
    bus, address, calibration_params, gpio = initialize_Sensors()

    # create a variable to control the while loop
    running = True
    timeTurnedOn: datetime.datetime = None

    # initialize to 60 minutes ago so it can turn on immediately
    timeTurnedOff: datetime.datetime = datetime.datetime.now() - datetime.timedelta(minutes=60)

    root = tk.Tk()
    root.title("Thermostat")
    root.geometry("1280x720")

    temperature_label = tk.Label(
        root,
        text="True Temperature: --.- °F",
        font=("Arial", 24),
        padx=20,
        pady=40,
    )
    temperature_label.pack(expand=True)

    stove_label = tk.Label(
        root,
        text="Pellet Stove: Unknown",
        font=("Arial", 20),
        padx=20,
        pady=10,
    )
    stove_label.pack()

    target_label = tk.Label(
        root,
        text="Target Temperature: --.- °F",
        font=("Arial", 20),
        padx=20,
        pady=10,
    )
    target_label.pack()

    time_on_label = tk.Label(
        root,
        text="Time since turned on: --.- hours",
        font=("Arial", 20),
        padx=20,
        pady=10,
    )
    time_on_label.pack()

    time_off_label = tk.Label(
        root,
        text="Time since turned off: --.- hours",
        font=("Arial", 20),
        padx=20,
        pady=10,
    )
    time_off_label.pack()

    def update_status(temperature, target_temperature, stove_state):
        temperature_label.config(text="True Temperature: {:.1f} °F".format(temperature))
        if target_temperature is None:
            target_label.config(text="Target Temperature: --.- °F")
        else:
            target_label.config(text="Target Temperature: {:.1f} °F".format(target_temperature))
        stove_label.config(text="Pellet Stove: {}".format("On" if stove_state else "Off"))

    def update_duration_labels():
        now = datetime.datetime.now()
        if timeTurnedOn is None:
            time_on_label.config(text="Time since turned on: --.- hours")
        else:
            hours_on = (now - timeTurnedOn).total_seconds() / 3600.0
            time_on_label.config(text="Time since turned on: {:.1f} hours".format(hours_on))

        if timeTurnedOff is None:
            time_off_label.config(text="Time since turned off: --.- hours")
        else:
            hours_off = (now - timeTurnedOff).total_seconds() / 3600.0
            time_off_label.config(text="Time since turned off: {:.1f} hours".format(hours_off))

    def on_close():
        nonlocal running
        running = False
        try:
            root.destroy()
        except tk.TclError:
            pass

    def update_gui():
        try:
            root.update()
            update_duration_labels()
        except tk.TclError:
            on_close()

    def sleep_with_gui(seconds):
        end_time = time.monotonic() + seconds
        while running and time.monotonic() < end_time:
            update_gui()
            time.sleep(min(0.1, max(0, end_time - time.monotonic())))

    root.protocol("WM_DELETE_WINDOW", on_close)
    update_gui()

    # Check if the file exists before opening it in 'a' mode (append mode)
    file_exists = os.path.isfile('sensor_readings_bme280.txt')
    file = open('sensor_readings_bme280.txt', 'a')

    # Write the header to the file if the file does not exist
    if not file_exists:
        file.write('Time and Date, temperature (ºC), temperature (ºF), humidity (%), pressure (hPa)\n')

    json_log_file = 'thermostat_readings.json'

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
    
    lastTemps = np.ndarray(10)
    trueTemperature = 0
    pellletStoveState = False

    currentSchedule = Schedule.Schedule()

    # take initial readings to fill the lastTemps array
    for i in range(10):
        temperature_celsius, humidity, pressure, timestamp_tz, temperature_fahrenheit = Read_Sensors(bus, address, calibration_params)
        lastTemps, trueTemperature = GetTrueTemperature(temperature_fahrenheit, lastTemps)
        update_status(trueTemperature, None, pellletStoveState)
        sleep_with_gui(2)
        if not running:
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
    
    # loop forever
    while running:
        try:
            temperature_celsius, humidity, pressure, timestamp_tz, temperature_fahrenheit = Read_Sensors(bus, address, calibration_params)
            
            lastTemps, trueTemperature = GetTrueTemperature(temperature_fahrenheit, lastTemps)

            currentTime = datetime.datetime.now()

            targetTemp = currentSchedule.get_target_temperature(currentTime)
            update_status(trueTemperature, targetTemp, pellletStoveState)
            update_gui()

            if timeTurnedOff is not None:
                timeSinceOff = (datetime.datetime.now() - timeTurnedOff).total_seconds()
            else:
                timeSinceOff = None

            if timeTurnedOn is not None:
                timeSinceOn = (datetime.datetime.now() - timeTurnedOn).total_seconds()
            else:
                timeSinceOn = None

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
            
            # Print the readings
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
                sleep_with_gui(3)
                timeTurnedOff = datetime.datetime.now()
                pellletStoveState = TurnPelletStoveOn(gpio, False)
                update_status(trueTemperature, targetTemp, pellletStoveState)
                append_json_reading(datetime.datetime.now(), trueTemperature, pellletStoveState)
                sleep_with_gui(3)
            else:
                sleep_with_gui(60)  # wait for 1 minute before next reading

        except KeyboardInterrupt:
            print('Program stopped')
            running = False
            file.close()
        except Exception as e:
            print('An unexpected error occurred:', str(e))
            running = False
            file.close()

    if not file.closed:
        file.close()

if __name__ == "__main__":
    __main__()
