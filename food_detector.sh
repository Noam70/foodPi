#!/bin/bash

USERNAME=$(whoami)

# ===== LOAD SECRETS =====
if [ -f "/home/$USERNAME/foodPi/.env" ]; then
    source "/home/$USERNAME/foodPi/.env"
else
    echo "Warning: .env configuration file not found!"
fi

# ===== CONFIGURATION =====
: "${SLEEP_PERIOD:=30}"

OUTPUT_DIR="/home/$USERNAME/foodPi/output"
PYTHON_ANALYZER="/home/$USERNAME/foodPi/analyze_and_notify.py"

# Path for the temporary manual override test trigger
TEST_TRIGGER_FILE="/tmp/force_food_test"

# State tracking variable (false means no delivery was there last check)
LAST_STATE="false"

mkdir -p "$OUTPUT_DIR"

echo "Starting Pi-Only foodPi service for user: $USERNAME..."

while true; do
    DAY_OF_WEEK=$(date +%u)
    CURRENT_TIME=$(date +%H%M)
    TODAY=$(date +%Y-%m-%d)
    STOP_FLAG_FILE="/tmp/foodpi_stopped_today"

    # If today's delivery was already confirmed via Telegram button, skip checks until tomorrow
    if [ -f "$STOP_FLAG_FILE" ] && [ "$(cat "$STOP_FLAG_FILE" 2>/dev/null)" = "$TODAY" ]; then
        echo "[$(date +%H:%M)] Today's delivery already confirmed. Skipping checks until tomorrow..."
        sleep 120
        continue
    fi

    # Condition: Check if within production hours (Mon, Tue, Thu 12:00-13:30) OR if the manual test file exists
    if { [[ "$DAY_OF_WEEK" =~ ^(1|2|4)$ ]] && [ "$CURRENT_TIME" -ge 1200 ] && [ "$CURRENT_TIME" -le 1330 ]; } || [ -f "$TEST_TRIGGER_FILE" ]; then
        
        # Handle Test Mode messaging and clean up the trigger file
        if [ -f "$TEST_TRIGGER_FILE" ]; then
            echo "[$(date)] !!! FORCE TEST MODE DETECTED !!! Bypassing time constraints..."
            rm "$TEST_TRIGGER_FILE"
        else
            echo "[$(date +"%d-%m-%Y_%H-%M-%S")] Within active delivery hours. Running check..."
        fi

        TIMESTAMP=$(date +"%d-%m-%Y_%H-%M-%S")
        FILENAME="$OUTPUT_DIR/food.jpg"

        # Safe 1500ms timeout allows the IMX708 sensor hardware to warm up and flush stale frame buffers
        rpicam-still -o "$FILENAME" --width 1280 --height 720 --nopreview --timeout 1500 || { 
            echo "Image capture failed!"
            sleep "$SLEEP_PERIOD"; 
            continue; 
        }

        # Run AI analysis and capture its exit code
        python3 "$PYTHON_ANALYZER" "$FILENAME"
        AI_RESULT=$?

        if [ $AI_RESULT -eq 0 ]; then
            # AI says delivery is present!
            if [ "$LAST_STATE" = "false" ]; then
                echo "[$TIMESTAMP] New delivery arrived! Sending alert..."
                LAST_STATE="true"
            else
                echo "[$TIMESTAMP] Delivery is still on the desk. Skipping duplicate alert."
            fi
        elif [ $AI_RESULT -eq 2 ]; then
            # Analysis error (camera/API failure) — don't touch LAST_STATE
            echo "[$TIMESTAMP] WARNING: Analysis error. Skipping this check, state unchanged."
        else
            # AI says desk is clear
            if [ "$LAST_STATE" = "true" ]; then
                echo "[$TIMESTAMP] Desk has been cleared."
            fi
            LAST_STATE="false"
        fi

        sleep "$SLEEP_PERIOD"
    else
        # If outside operational hours and no test file is found, sleep for 2 minutes to conserve CPU
        echo "[$(date +%H:%M)] Outside tracking window (Mon,Tue,Thu 12:00-13:30). Sleeping..."
        sleep 120
    fi
done