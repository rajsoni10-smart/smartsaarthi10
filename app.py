from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import json
import os
from flask import Flask, jsonify, request
import firebase_admin
from firebase_admin import credentials, firestore

app = Flask(__name__)

# बाहर से नोट किए गए coordinates (Render Env Vars से override हो सकते हैं)
ANCHOR_LAT = float(os.getenv("GPS_ANCHOR_LAT", "23.528251"))
ANCHOR_LNG = float(os.getenv("GPS_ANCHOR_LNG", "74.422706"))
IST = ZoneInfo("Asia/Kolkata")


def init_firestore():
    if not firebase_admin._apps:
        raw_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        if raw_json:
            if (raw_json.startswith("'") and raw_json.endswith("'")) or (
                raw_json.startswith('"') and raw_json.endswith('"')
            ):
                raw_json = raw_json[1:-1]
            cred_dict = json.loads(raw_json)
            if isinstance(cred_dict.get("private_key"), str):
                cred_dict["private_key"] = cred_dict["private_key"].replace("\\n", "\n")
            firebase_admin.initialize_app(credentials.Certificate(cred_dict))
        else:
            secret_path = "/etc/secrets/firebase-service-account.json"
            if os.path.exists(secret_path):
                firebase_admin.initialize_app(credentials.Certificate(secret_path))
            else:
                raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON is missing or empty")
    return firestore.client()


db = init_firestore()
DEVICE_DOC = db.collection("devices").document("smart_sarthi_esp32")


def now_ist_str() -> str:
    return datetime.now(timezone.utc).astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def is_valid_coord(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


@app.get("/")
def health():
    return jsonify({
        "status": "ok",
        "service": "smartsaarthi10",
        "anchor_lat": ANCHOR_LAT,
        "anchor_lng": ANCHOR_LNG,
        "time_ist": now_ist_str(),
    }), 200


@app.post("/api/telemetry")
def telemetry():
    data = request.get_json(silent=True) or {}

    snap = DEVICE_DOC.get()
    prev = snap.to_dict() if snap.exists else {}

    gps_valid = bool(data.get("gps_valid", False))
    satellites = int(data.get("satellites", 0) or 0)
    raw_lat = data.get("lat")
    raw_lng = data.get("lng")

    anchor_lat = float(prev.get("anchor_lat", ANCHOR_LAT))
    anchor_lng = float(prev.get("anchor_lng", ANCHOR_LNG))

    last_known_lat = prev.get("last_known_lat", anchor_lat)
    last_known_lng = prev.get("last_known_lng", anchor_lng)
    last_fix_ist = prev.get("last_fix_ist", "")

    now_utc = datetime.now(timezone.utc)
    now_ist = now_ist_str()

    # केवल असली GPS lock पर ही last_known अपडेट करें; इंडोर में पुराना/जीरो overwrite नहीं होगा
    if gps_valid and is_valid_coord(raw_lat) and is_valid_coord(raw_lng):
        if not (float(raw_lat) == 0.0 and float(raw_lng) == 0.0):
            last_known_lat = float(raw_lat)
            last_known_lng = float(raw_lng)
            last_fix_ist = now_ist

    buzzer_beep = bool(prev.get("pending_beep", False))
    beep_times = int(prev.get("pending_beep_times", 0) or 0)
    beep_duration_ms = int(prev.get("pending_beep_duration_ms", 150) or 150)

    has_last_known = is_valid_coord(last_known_lat) and is_valid_coord(last_known_lng)
    active_lat = float(last_known_lat) if has_last_known else anchor_lat
    active_lng = float(last_known_lng) if has_last_known else anchor_lng

    doc_update = {
        "device": data.get("device", "Smart Sarthi ESP32"),
        "rfid_uid": data.get("rfid_uid", "-"),
        "rfid_event": data.get("rfid_event", "None"),
        "ir_motion": bool(data.get("ir_motion", False)),
        "gas_raw": int(data.get("gas_raw", 0) or 0),
        "gas_alert": bool(data.get("gas_alert", False)),
        "temp_c": float(data.get("temp_c", 0.0) or 0.0),
        "humidity": float(data.get("humidity", 0.0) or 0.0),
        "speed_kmph": float(data.get("speed_kmph", 0.0) or 0.0),
        "satellites": satellites,
        "gps_valid": gps_valid,
        "gps_mode": "LIVE" if gps_valid else "LAST_KNOWN",
        "active_lat": active_lat,
        "active_lng": active_lng,
        "last_known_lat": active_lat,
        "last_known_lng": active_lng,
        "anchor_lat": anchor_lat,
        "anchor_lng": anchor_lng,
        "last_fix_ist": last_fix_ist,
        "buzzer_active": bool(data.get("buzzer_active", False)),
        "device_time_ist": data.get("device_time_ist") or now_ist,
        "updated_at_utc": now_utc.isoformat(),
        "updated_at_ist": now_ist,
        "pending_beep": False,
        "pending_beep_times": 0,
        "pending_beep_duration_ms": 150,
    }

    DEVICE_DOC.set(doc_update, merge=True)

    return jsonify({
        "status": "ok",
        "gps_mode": doc_update["gps_mode"],
        "updated_at_ist": now_ist,
        "buzzer_beep": buzzer_beep,
        "beep_times": beep_times if buzzer_beep else 0,
        "beep_duration_ms": beep_duration_ms,
    }), 200


@app.get("/api/telemetry/latest")
def latest_telemetry():
    snap = DEVICE_DOC.get()
    if not snap.exists:
        return jsonify({
            "gps_mode": "ANCHOR",
            "active_lat": ANCHOR_LAT,
            "active_lng": ANCHOR_LNG,
            "anchor_lat": ANCHOR_LAT,
            "anchor_lng": ANCHOR_LNG,
            "updated_at_ist": now_ist_str(),
        }), 200

    payload = snap.to_dict() or {}
    payload["updated_at_ist"] = payload.get("updated_at_ist") or now_ist_str()
    return jsonify(payload), 200


@app.post("/api/anchor")
def save_anchor():
    body = request.get_json(silent=True) or {}
    lat = body.get("lat")
    lng = body.get("lng")
    if not (is_valid_coord(lat) and is_valid_coord(lng)):
        return jsonify({"status": "error", "message": "Valid lat/lng required"}), 400

    now_ist = now_ist_str()
    DEVICE_DOC.set({
        "anchor_lat": float(lat),
        "anchor_lng": float(lng),
        "anchor_updated_ist": now_ist,
    }, merge=True)

    return jsonify({
        "status": "ok",
        "anchor_lat": float(lat),
        "anchor_lng": float(lng),
        "anchor_updated_ist": now_ist,
    }), 200
    
@app.get("/dashboard")
def dashboard():
    return """
    <!doctype html>
    <html>
    <head><meta charset="utf-8"><title>Smart Saarthi</title></head>
    <body style="font-family:sans-serif;padding:24px">
      <h2>Smart Saarthi Live Telemetry</h2>
      <pre id="out">Loading...</pre>
      <script>
        async function loadData() {
          const r = await fetch('/api/telemetry/latest', { cache: 'no-store' });
          const d = await r.json();
          document.getElementById('out').textContent = JSON.stringify(d, null, 2);
        }
        loadData();
        setInterval(loadData, 3000);
      </script>
    </body>
    </html>
    """, 200
