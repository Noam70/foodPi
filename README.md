# foodPi 🍔📦

An automated office food delivery monitoring system built for the Raspberry Pi Zero 2 W. Using an official camera module and Google's Gemini 2.5 Flash Vision API, **foodPi** watches a designated drop-off desk, filters out false positives (like everyday office snacks or loose fruit), and instantly messages a Telegram channel the moment a commercial courier delivery arrives.

## 🚀 Features
* **Smart Filtering:** Trained via prompt architecture to differentiate between commercial deliveries (takeout bags, pizza boxes, stacked plastic containers with receipts) and personal desk property (loose fruits, coffee mugs, meal-prep containers).
* **State-Aware Logic:** Monitors the desk continuously but tracks states to ensure you only receive **one single alert** when a delivery lands, preventing message spam.
* **Scheduled Operations:** Restricts active tracking hours to peak delivery windows (**Monday, Tuesday, Thursday from 12:00 to 13:30**) to minimize resource usage.
* **On-Demand Test Mode:** Bypasses production schedule rules at any time via a command-line trigger for debugging and setup adjustment.
* **Resilient Architecture:** Configured as a background Linux service (`systemd`) that runs automatically on boot and handles runtime crashes safely.

---

## 🛠️ Hardware Requirements
* **Raspberry Pi Zero 2 W** (Running Raspberry Pi OS Bookworm or newer)
* **Raspberry Pi Camera Module 3** (IMX708 sensor or compatible)
* Stable Wi-Fi connectivity

---

## 📂 Project Structure
```text
foodPi/
├── food_detector.sh         # Main Controller Loop (Bash Service Daemon)
├── analyze_and_notify.py    # Vision AI Analysis & Telegram Alert Handler
├── .env                     # Hidden environment configuration keys (API credentials)
└── README.md                # Project documentation
