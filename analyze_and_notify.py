import sys
import os
import json
import time
import requests
import shutil
from datetime import date
from google import genai
from google.genai import types

STOP_FLAG_FILE = "/tmp/foodpi_stopped_today"
CALLBACK_POLL_SECONDS = 40
CALLBACK_POLL_INTERVAL = 2
PREVIOUS_IMAGE_PATH = f"/tmp/foodpi_previous_delivery_{date.today().isoformat()}.jpg"

def send_telegram_alert_with_buttons(message, image_path=None):
    """Sends a delivery alert with inline Yes/No buttons. Returns the sent message_id, or None on failure."""
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        print("Telegram configuration missing from environment variables.")
        return None

    reply_markup = {
        "inline_keyboard": [[
            {"text": "It's mine ✅", "callback_data": "mine"}
        ]]
    }

    try:
        if image_path and os.path.exists(image_path):
            url = f"https://api.telegram.org/bot{token}/sendPhoto"
            with open(image_path, "rb") as photo:
                response = requests.post(url, data={
                    "chat_id": chat_id,
                    "caption": message,
                    "parse_mode": "Markdown",
                    "reply_markup": json.dumps(reply_markup)
                }, files={"photo": photo})
        else:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(url, json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "Markdown",
                "reply_markup": reply_markup
            })

        if response.status_code != 200:
            print(f"Telegram API Error: {response.text}")
            return None

        return response.json().get("result", {}).get("message_id")

    except Exception as e:
        print(f"Failed to send Telegram alert: {e}")
        return None

def answer_callback_query(callback_query_id, text=""):
    """Acknowledges a button tap so Telegram stops showing the loading spinner."""
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text}
        )
    except Exception:
        pass

def poll_for_confirmation(sent_message_id):
    """
    Polls getUpdates for up to CALLBACK_POLL_SECONDS looking for a button tap
    on the alert we just sent. Returns True if 'mine' was tapped, False otherwise
    (includes 'not_mine' tap, timeout, or any error).
    """
    token = os.environ.get("TELEGRAM_TOKEN")
    if not token or not sent_message_id:
        return False

    deadline = time.time() + CALLBACK_POLL_SECONDS
    offset = None

    while time.time() < deadline:
        try:
            params = {"timeout": 1}
            if offset is not None:
                params["offset"] = offset

            response = requests.get(
                f"https://api.telegram.org/bot{token}/getUpdates",
                params=params,
                timeout=5
            )
            updates = response.json().get("result", [])

            for update in updates:
                offset = update["update_id"] + 1
                callback = update.get("callback_query")
                if not callback:
                    continue

                tapped_message_id = callback.get("message", {}).get("message_id")
                if tapped_message_id != sent_message_id:
                    continue

                choice = callback.get("data")
                answer_callback_query(callback["id"], text="Got it! Stopping checks for today.")
                return choice == "mine"

        except Exception as e:
            print(f"Polling for confirmation failed: {e}")

        time.sleep(CALLBACK_POLL_INTERVAL)

    return False

def write_stop_flag():
    """Writes today's date to the stop-flag file so the shell loop can skip checks for the rest of the day."""
    try:
        with open(STOP_FLAG_FILE, "w") as f:
            f.write(date.today().isoformat())
    except Exception as e:
        print(f"Failed to write stop flag: {e}")

def load_image_bytes(path):
    with open(path, "rb") as f:
        return f.read()

def analyze_image():
    if len(sys.argv) < 2:
        print("Error: No image path provided.")
        return None

    image_path = sys.argv[1]
    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        print("Error: Missing required environment variables! Did you source the .env file?")
        return None

    try:
        client = genai.Client(api_key=api_key)

        current_image_bytes = load_image_bytes(image_path)
        current_image_part = types.Part.from_bytes(
            data=current_image_bytes,
            mime_type="image/jpeg",
        )

        # If we have a previous delivery image, compare the two frames
        if os.path.exists(PREVIOUS_IMAGE_PATH):
            previous_image_bytes = load_image_bytes(PREVIOUS_IMAGE_PATH)
            previous_image_part = types.Part.from_bytes(
                data=previous_image_bytes,
                mime_type="image/jpeg",
            )

            prompt = (
                "You are an automated corporate office monitor checking a delivery counter. "
                "You will be given two images: the PREVIOUS frame and the CURRENT frame.\n\n"
                "Your task is to determine if a NEW commercial food delivery has appeared that was NOT present in the previous frame.\n\n"
                "RULES:\n"
                "1. If the current frame shows new commercial delivery items (brown paper bags, stacked plastic containers, "
                "branded restaurant bags, pizza boxes, delivery receipts) that were NOT in the previous frame, that is a new delivery.\n"
                "2. If the same delivery items from the previous frame are still sitting there unchanged, that is NOT a new delivery.\n"
                "3. Ignore individual loose fruits, personal mugs, water bottles, keyboards, or household items.\n\n"
                "Respond strictly with a JSON object with a single boolean field. "
                'Format: {"delivery_present": true} if a new delivery appeared, {"delivery_present": false} otherwise.'
            )

            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[
                    "PREVIOUS frame:", previous_image_part,
                    "CURRENT frame:", current_image_part,
                    prompt
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                ),
            )

        else:
            # No previous image — fall back to single-frame detection
            prompt = (
                "You are an automated corporate office monitor checking a specific drop-off counter. "
                "Your objective is to determine if a commercial food courier has just delivered an order.\n\n"
                "CRITICAL COURIER DETECTION RULES:\n"
                "1. POSITIVE IDENTIFIERS: Look for commercial delivery traits. This includes standard brown "
                "paper takeout bags (often with handles folded or standing tall), stacks of disposable plastic "
                "containers, restaurant branded plastic bags, delivery receipts/stickers taped to packages, or "
                "cardboard pizza boxes.\n"
                "2. NEGATIVE IDENTIFIERS: Ignore individual loose fruits (like single apples, bananas, or citrus), "
                "personal coffee mugs, reusable water bottles, loose pens, keyboards, or standalone household plates "
                "that indicate an employee brought a home snack.\n\n"
                "Evaluate the desk carefully. Is a new commercial food delivery present on the counter? "
                "Respond strictly with a JSON object containing a single boolean field. "
                'Format example: {"delivery_present": true} or {"delivery_present": false}'
            )

            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[current_image_part, prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                ),
            )

        result_text = response.text.strip()
        data = json.loads(result_text)
        is_delivery = data.get("delivery_present", False)

        # Save current image as the new "previous" frame for next comparison
        shutil.copy2(image_path, PREVIOUS_IMAGE_PATH)

        return is_delivery

    except Exception as e:
        print(f"AI Analysis processing failed: {e}")
        return None

if __name__ == "__main__":
    image_path = sys.argv[1] if len(sys.argv) >= 2 else None
    result = analyze_image()

    if result is True:
        print("DELIVERY_DETECTED")
        message_id = send_telegram_alert_with_buttons(
            "🔔 *foodPi Notification:* A fresh food delivery has arrived on the office desk! 🍔📦\n"
            "Is this yours?",
            image_path=image_path
        )

        confirmed_mine = poll_for_confirmation(message_id)
        if confirmed_mine:
            print("CONFIRMED_MINE")
            write_stop_flag()
        else:
            print("NOT_CONFIRMED")

        sys.exit(0)
    elif result is False:
        print("NO_DELIVERY")
        sys.exit(1)
    else:
        print("ANALYSIS_ERROR")
        sys.exit(2)
