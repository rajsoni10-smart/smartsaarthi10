import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import firebase_admin
from firebase_admin import credentials, firestore
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

try:
    IST = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST = timezone(timedelta(hours=5, minutes=30))

DEFAULT_STUDENTS = {
    "C3DBF705": {"name": "Aarav Sharma", "class": "5-A", "parent_phone": "+91-98XXX-XXXXX"},
    "F9843207": {"name": "Ananya Verma", "class": "3-B", "parent_phone": "+91-97XXX-XXXXX"},
}


def init_firestore():
    raw_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    local_key = os.path.join(os.path.dirname(os.path.abspath(__file__)), "serviceAccountKey.json")

    if not firebase_admin._apps:
        if raw_json:
            cred = credentials.Certificate(json.loads(raw_json))
            firebase_admin.initialize_app(cred)
        elif os.path.exists(local_key):
            cred = credentials.Certificate(local_key)
            firebase_admin.initialize_app(cred)
        else:
            raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON is missing or empty")

    return firestore.client()


db = init_firestore()
TELEMETRY_DOC = db.collection("smart_sarthi").document("latest")
STUDENTS_COL = db.collection("smart_sarthi_students")
ALERTS_COL = db.collection("smart_sarthi_alerts")

DEFAULT_STATE = {
    "device": "Smart Sarthi ESP32",
    "rfid_uid": "-",
    "rfid_event": "IDLE",
    "student_name": "Waiting for Scan",
    "student_class": "-",
    "ir_motion": False,
    "gas_raw": 0,
    "gas_alert": False,
    "temp_c": 0.0,
    "humidity": 0.0,
    "gps_valid": False,
    "gps_mode": "DEFAULT",
    "lat": 26.9124,
    "lng": 75.7873,
    "active_lat": 26.9124,
    "active_lng": 75.7873,
    "anchor_lat": 26.9124,
    "anchor_lng": 75.7873,
    "last_known_lat": 26.9124,
    "last_known_lng": 75.7873,
    "last_fix_ist": "",
    "speed_kmph": 0.0,
    "satellites": 0,
    "buzzer_active": False,
    "pending_beep": False,
    "pending_beep_times": 0,
    "pending_beep_duration_ms": 150,
    "device_time_ist": "",
    "updated_at_ist": "",
    "updated_at_utc": "",
}


def now_ist_str():
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def now_utc_iso():
    return datetime.now(timezone.utc).isoformat()


def seed_default_students_if_empty():
    docs = list(STUDENTS_COL.limit(1).stream())
    if not docs:
        for uid, info in DEFAULT_STUDENTS.items():
            STUDENTS_COL.document(uid).set(info)


seed_default_students_if_empty()


def get_students_map():
    result = {}
    for doc in STUDENTS_COL.stream():
        result[doc.id.upper()] = doc.to_dict() or {}
    return result


def add_alert(message: str):
    now_t = datetime.now(IST).strftime("%H:%M:%S")
    ALERTS_COL.add({
        "time": now_t,
        "message": message,
        "created_at": datetime.now(timezone.utc),
    })


def get_recent_alerts(limit=8):
    docs = (
        ALERTS_COL.order_by("created_at", direction=firestore.Query.DESCENDING)
        .limit(limit)
        .stream()
    )
    items = []
    for d in docs:
        data = d.to_dict() or {}
        items.append({"time": data.get("time", ""), "message": data.get("message", "")})
    return items


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Smart Sarthi — Live Cloud GUI</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" crossorigin="" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" crossorigin=""></script>
  <style>
    * { box-sizing: border-box; font-family: 'Segoe UI', system-ui, sans-serif; }
    body { margin: 0; background: #070b14; color: #f8fafc; padding: 16px; }
    .topbar {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      background: #111827; border: 1px solid #334155; border-radius: 18px; padding: 14px 20px; margin-bottom: 16px; gap: 10px;
    }
    .topbar h1 { margin: 0; font-size: 1.3rem; color: #fbbf24; }
    .topbar p { margin: 4px 0 0; font-size: 0.85rem; color: #cbd5e1; }
    .badge { padding: 6px 12px; border-radius: 999px; font-size: 0.8rem; font-weight: 700; background: #1e293b; border: 1px solid #475569; }
    .ok { color: #34d399; border-color: #10b981; }
    .warn { color: #fbbf24; border-color: #f59e0b; }
    .alert { color: #fca5a5; border-color: #ef4444; background: rgba(239,68,68,0.2); }
    .grid { display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; }
    @media (max-width: 960px) { .grid { grid-template-columns: 1fr; } }
    .card { background: #0f172a; border: 1px solid #2563eb; border-radius: 22px; padding: 16px; }
    .rfid-card { border-color: #8b5cf6; margin-bottom: 14px; }
    #map { width: 100%; height: 340px; border-radius: 16px; background: #020617; margin-bottom: 12px; }
    .sensors { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
    @media (max-width: 640px) { .sensors { grid-template-columns: 1fr; } }
    .mini { background: #111827; border: 1px solid #334155; border-radius: 16px; padding: 12px; }
    .val { font-size: 1.3rem; font-weight: 800; margin-top: 4px; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
    input, button { padding: 8px 12px; border-radius: 10px; border: 1px solid #475569; background: #1e293b; color: #f8fafc; }
    button { cursor: pointer; font-weight: 700; }
    .btn-primary { background: #7c3aed; border-color: #a78bfa; }
    ul { list-style: none; padding: 0; margin: 10px 0 0; max-height: 120px; overflow-y: auto; }
    li { padding: 5px 0; border-bottom: 1px solid #1e293b; font-size: 0.84rem; }
    a { color: #60a5fa; }
  </style>
</head>
<body>
  <div class="topbar">
    <div>
      <h1>SMART SARTHI — Live Cloud GUI</h1>
      <p>Updated: <span id="upd">-</span> • GPS Mode: <span id="gps_mode">-</span></p>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <span id="link_badge" class="badge warn">Checking...</span>
      <span id="buzzer_badge" class="badge ok">Buzzer: OFF</span>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <div id="map"></div>
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <div>
          <strong id="coords">26.91240, 75.78730</strong> • Speed: <span id="speed">0.0</span> km/h • Sats: <span id="sats">0</span>
        </div>
        <a id="map_link" href="#" target="_blank">Open Google Maps</a>
      </div>
    </div>

    <div>
      <div class="card rfid-card">
        <div style="color:#c4b5fd;font-weight:700;">RFID Student Tracker</div>
        <div id="student_name" style="font-size:1.6rem;font-weight:800;margin-top:4px;">Waiting for Scan</div>
        <div style="color:#cbd5e1;font-size:0.9rem;">UID: <strong id="rfid_uid">-</strong> • Class: <strong id="student_class">-</strong> • Event: <strong id="rfid_event">IDLE</strong></div>
        <ul id="alerts"></ul>

        <div class="row">
          <input id="inp_uid" placeholder="UID (e.g. C3DBF705)" />
          <input id="inp_name" placeholder="Student Name" />
          <input id="inp_class" placeholder="Class (5-A)" style="width:90px;" />
          <button class="btn-primary" onclick="saveStudent()">Save</button>
        </div>
        <div id="students_list" class="row"></div>
      </div>

      <div class="sensors">
        <div class="mini"><div style="color:#f9a8d4;font-size:0.8rem;">IR Motion</div><div id="ir_val" class="val">Clear</div></div>
        <div class="mini"><div style="color:#5eead4;font-size:0.8rem;">Temp / Humidity</div><div id="env_val" class="val">0.0°C / 0%</div></div>
        <div class="mini"><div style="color:#6ee7b7;font-size:0.8rem;">Gas ADC</div><div id="gas_val" class="val">0</div></div>
      </div>

      <div class="row" style="margin-top:14px;">
        <button onclick="sim({rfid_uid:'C3DBF705',rfid_event:'BUS_BOARDED'})">Test Boarded</button>
        <button onclick="sim({rfid_uid:'C3DBF705',rfid_event:'BUS_DROPPED'})">Test Dropped</button>
        <button onclick="sim({gas_raw:3200,gas_alert:true,buzzer_active:true})">Test Gas Alert</button>
        <button onclick="sim({ir_motion:false,gas_raw:300,gas_alert:false,buzzer_active:false})">Reset</button>
      </div>
    </div>
  </div>

  <script>
    const map = L.map('map').setView([26.9124, 75.7873], 15);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19 }).addTo(map);
    const marker = L.marker([26.9124, 75.7873]).addTo(map);

    async function loadStudents() {
      const r = await fetch('/api/students', { cache: 'no-store' });
      const data = await r.json();
      const box = document.getElementById('students_list');
      box.innerHTML = Object.entries(data).map(([uid, info]) =>
        `<span class="badge">${info.name} (${info.class}) • ${uid}</span>`
      ).join('');
    }

    async function saveStudent() {
      const uid = document.getElementById('inp_uid').value.trim().toUpperCase();
      const name = document.getElementById('inp_name').value.trim();
      const studentClass = document.getElementById('inp_class').value.trim() || 'General';
      if (!uid || !name) return alert('UID aur Name dono dalein');
      await fetch('/api/students', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ uid, name, class: studentClass })
      });
      document.getElementById('inp_uid').value = '';
      document.getElementById('inp_name').value = '';
      document.getElementById('inp_class').value = '';
      loadStudents();
    }

    async function sim(payload) {
      await fetch('/api/telemetry', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      refresh();
    }

    async function refresh() {
      try {
        const r = await fetch('/api/telemetry/latest', { cache: 'no-store' });
        const d = await r.json();
        document.getElementById('upd').textContent = d.updated_at_ist || '-';
        document.getElementById('gps_mode').textContent = d.gps_mode || '-';
        document.getElementById('link_badge').textContent = d.updated_at_ist ? 'LIVE' : 'WAITING';
        document.getElementById('link_badge').className = d.updated_at_ist ? 'badge ok' : 'badge warn';

        const bz = document.getElementById('buzzer_badge');
        bz.textContent = d.buzzer_active ? 'Buzzer: ALARM' : 'Buzzer: OFF';
        bz.className = d.buzzer_active ? 'badge alert' : 'badge ok';

        document.getElementById('student_name').textContent = d.student_name || 'Waiting for Scan';
        document.getElementById('student_class').textContent = d.student_class || '-';
        document.getElementById('rfid_uid').textContent = d.rfid_uid || '-';
        document.getElementById('rfid_event').textContent = d.rfid_event || 'IDLE';

        document.getElementById('ir_val').textContent = d.ir_motion ? 'Motion!' : 'Clear';
        document.getElementById('env_val').textContent = `${Number(d.temp_c || 0).toFixed(1)}°C / ${Number(d.humidity || 0).toFixed(0)}%`;
        document.getElementById('gas_val').textContent = `${d.gas_raw ?? 0}${d.gas_alert ? ' ALERT' : ''}`;

        const lat = Number(d.active_lat ?? d.lat ?? 26.9124);
        const lng = Number(d.active_lng ?? d.lng ?? 75.7873);
        document.getElementById('coords').textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
        document.getElementById('speed').textContent = Number(d.speed_kmph || 0).toFixed(1);
        document.getElementById('sats').textContent = d.satellites ?? 0;
        document.getElementById('map_link').href = `https://maps.google.com/?q=${lat},${lng}`;
        marker.setLatLng([lat, lng]);
        map.panTo([lat, lng]);

        const alerts = d.alerts || [];
        document.getElementById('alerts').innerHTML = alerts.map(a => `<li>[${a.time}] ${a.message}</li>`).join('');
      } catch (e) {
        console.error(e);
      }
    }

    loadStudents();
    refresh();
    setInterval(refresh, 3000);
  </script>
</body>
</html>
"""


@app.get("/")
def root():
    return jsonify({"status": "ok", "service": "Smart Sarthi Cloud API"}), 200


@app.get("/dashboard")
def dashboard():
    return render_template_string(DASHBOARD_HTML), 200


@app.get("/api/telemetry/latest")
def telemetry_latest():
    snap = TELEMETRY_DOC.get()
    data = dict(DEFAULT_STATE)
    if snap.exists:
        data.update(snap.to_dict() or {})
    data["alerts"] = get_recent_alerts(8)
    return jsonify(data), 200


@app.get("/api/students")
def get_students():
    return jsonify(get_students_map()), 200


@app.post("/api/students")
def upsert_student():
    body = request.get_json(force=True, silent=True) or {}
    uid = str(body.get("uid", "")).strip().upper()
    name = str(body.get("name", "")).strip()
    student_class = str(body.get("class", "General")).strip() or "General"
    if not uid or not name:
        return jsonify({"error": "uid and name required"}), 400
    payload = {"name": name, "class": student_class, "parent_phone": "Registered Parent"}
    STUDENTS_COL.document(uid).set(payload)
    return jsonify({"status": "saved", "uid": uid, "student": payload}), 200


@app.post("/api/telemetry")
def receive_telemetry():
    data = request.get_json(force=True, silent=True) or {}
    snap = TELEMETRY_DOC.get()
    current = dict(DEFAULT_STATE)
    if snap.exists:
        current.update(snap.to_dict() or {})

    for key in [
        "device", "rfid_uid", "rfid_event", "ir_motion", "gas_raw", "gas_alert",
        "temp_c", "humidity", "gps_valid", "speed_kmph", "satellites",
        "buzzer_active", "device_time_ist",
    ]:
        if key in data:
            current[key] = data[key]

    lat = float(data.get("lat", current.get("lat", 26.9124)) or 0.0)
    lng = float(data.get("lng", current.get("lng", 75.7873)) or 0.0)
    gps_valid = bool(data.get("gps_valid", False))

    if gps_valid and (lat != 0.0 or lng != 0.0):
        current["lat"] = lat
        current["lng"] = lng
        current["active_lat"] = lat
        current["active_lng"] = lng
        current["last_known_lat"] = lat
        current["last_known_lng"] = lng
        current["gps_mode"] = "LIVE_FIX"
        current["last_fix_ist"] = now_ist_str()
    else:
        current["active_lat"] = current.get("last_known_lat", 26.9124)
        current["active_lng"] = current.get("last_known_lng", 75.7873)
        current["lat"] = current["active_lat"]
        current["lng"] = current["active_lng"]
        current["gps_mode"] = "LAST_KNOWN"

    uid = str(current.get("rfid_uid", "-")).strip().upper()
    event = str(current.get("rfid_event", "IDLE")).strip()
    students = get_students_map()

    if uid and uid != "-" and event not in ("IDLE", "None", ""):
        info = students.get(uid, {"name": f"Student ({uid})", "class": "Unregistered"})
        current["student_name"] = info.get("name", f"Student ({uid})")
        current["student_class"] = info.get("class", "Unregistered")
        msg = f"{event}: {current['student_name']} ({current['student_class']})"
        recent = get_recent_alerts(1)
        if not recent or recent[0]["message"] != msg:
            add_alert(msg)

    current["updated_at_ist"] = now_ist_str()
    current["updated_at_utc"] = now_utc_iso()

    TELEMETRY_DOC.set(current)

    return jsonify({
        "status": "ok",
        "gps_mode": current["gps_mode"],
        "buzzer_beep": bool(current.get("buzzer_active", False)),
        "beep_times": 2 if current.get("buzzer_active", False) else 0,
        "beep_duration_ms": 150,
        "updated_at_ist": current["updated_at_ist"],
    }), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
