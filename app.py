import json
import os
from datetime import datetime
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

STUDENTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "students.json")

DEFAULT_STUDENTS = {
    "C3DBF705": {"name": "Aarav Sharma", "class": "5-A", "parent_phone": "+91-98XXX-XXXXX"},
    "F9843207": {"name": "Ananya Verma", "class": "3-B", "parent_phone": "+91-97XXX-XXXXX"},
}


def load_students():
    if os.path.exists(STUDENTS_FILE):
        try:
            with open(STUDENTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    save_students(DEFAULT_STUDENTS)
    return dict(DEFAULT_STUDENTS)


def save_students(students_dict):
    with open(STUDENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(students_dict, f, indent=2, ensure_ascii=False)


STUDENT_MAP = load_students()

state = {
    "device": "Smart Sarthi ESP32",
    "last_updated": "--:--:--",
    "rfid_uid": "-",
    "student_name": "Waiting for Scan",
    "student_class": "-",
    "rfid_event": "IDLE",
    "ir_motion": False,
    "gas_raw": 0,
    "gas_alert": False,
    "temp_c": 0.0,
    "humidity": 0.0,
    "lat": 26.9124,
    "lng": 75.7873,
    "speed_kmph": 0.0,
    "satellites": 0,
    "buzzer_active": False,
    "parent_alerts": [],
}


def add_parent_alert(message: str):
    now = datetime.now().strftime("%H:%M:%S")
    state["parent_alerts"].insert(0, {"time": now, "message": message})
    state["parent_alerts"] = state["parent_alerts"][:8]


def process_rfid_event(uid: str, event: str):
    clean_uid = (uid or "").strip().upper()
    if not clean_uid or clean_uid == "-" or event in ("IDLE", "None"):
        return
    state["rfid_uid"] = clean_uid
    info = STUDENT_MAP.get(
        clean_uid,
        {"name": f"Student ({clean_uid})", "class": "Unregistered", "parent_phone": "Registered Parent"},
    )
    state["student_name"] = info["name"]
    state["student_class"] = info["class"]

    event_labels = {
        "BUS_BOARDED": f"Bus Boarded: {info['name']} ({info['class']}) entered the school bus.",
        "BUS_DROPPED": f"Bus Dropped: {info['name']} ({info['class']}) dropped safely at school.",
        "SCHOOL_ATTENDANCE": f"School Attendance Marked: {info['name']} scanned at school RFID.",
    }
    msg = event_labels.get(event, f"RFID Event {event} for {info['name']}")
    if not state["parent_alerts"] or state["parent_alerts"][0]["message"] != msg:
        add_parent_alert(msg)


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Smart Sarthi — School Bus Safety GUI</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" crossorigin="" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" crossorigin=""></script>
  <style>
    * { box-sizing: border-box; font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; }
    body {
      margin: 0;
      background: radial-gradient(circle at top left, #111827, #070b14 70%);
      color: #f9fafb;
      padding: 18px;
    }

    /* Top Header Bar */
    .topbar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      background: linear-gradient(135deg, #1e1b4b, #0f172a);
      border: 1px solid #312e81;
      border-radius: 20px;
      padding: 14px 22px;
      margin-bottom: 18px;
      gap: 12px;
      box-shadow: 0 10px 25px rgba(0, 0, 0, 0.35);
    }
    .brand h1 { margin: 0; font-size: 1.45rem; color: #fbbf24; letter-spacing: 0.4px; }
    .brand p { margin: 4px 0 0; color: #cbd5e1; font-size: 0.88rem; }
    .badges { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .badge {
      padding: 7px 14px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 0.82rem;
      background: #1e293b;
      border: 1px solid #334155;
    }
    .badge.ok { color: #34d399; border-color: rgba(52, 211, 153, 0.45); background: rgba(6, 78, 59, 0.35); }
    .badge.offline { color: #fbbf24; border-color: rgba(251, 191, 36, 0.45); background: rgba(120, 53, 15, 0.35); }
    .badge.alert {
      background: rgba(239, 68, 68, 0.25);
      color: #fca5a5;
      border-color: #ef4444;
      animation: pulse 1s infinite;
    }
    @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }

    /* Custom Layout */
    .dashboard-layout {
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 18px;
      align-items: stretch;
    }
    @media (max-width: 980px) {
      .dashboard-layout { grid-template-columns: 1fr; }
    }

    /* 1. BIG & ROUNDED LOCATION CARD (Royal Blue Theme) */
    .location-card {
      background: linear-gradient(160deg, #0c2442 0%, #0f172a 100%);
      border: 2px solid #2563eb;
      border-radius: 32px;
      padding: 20px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      box-shadow: 0 14px 34px rgba(37, 99, 235, 0.22);
    }
    .loc-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 12px;
    }
    .loc-header h2 {
      margin: 0;
      font-size: 1.15rem;
      color: #60a5fa;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .live-bus-tag {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      background: rgba(37, 99, 235, 0.25);
      color: #93c5fd;
      border: 1px solid rgba(96, 165, 250, 0.45);
    }
    .live-dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: #22c55e;
      box-shadow: 0 0 10px #22c55e;
      animation: pulse 1.2s infinite;
    }
    .live-dot.idle {
      background: #f59e0b;
      box-shadow: none;
      animation: none;
    }

    .map-shell {
      position: relative;
      width: 100%;
      height: 360px;
      border-radius: 24px;
      overflow: hidden;
      border: 2px solid #1d4ed8;
      background: #091326;
      margin-bottom: 14px;
    }
    #bus_map { width: 100%; height: 100%; z-index: 1; }
    .radar-fallback {
      position: absolute;
      inset: 0;
      display: none;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      background: radial-gradient(circle, rgba(37,99,235,0.22) 0%, #091326 75%);
      color: #93c5fd;
      text-align: center;
      padding: 16px;
    }
    .road-line {
      width: 80%;
      height: 6px;
      background: repeating-linear-gradient(90deg, #60a5fa 0 18px, transparent 18px 32px);
      border-radius: 999px;
      margin-top: 14px;
      animation: roadMove 1.2s linear infinite;
    }
    @keyframes roadMove {
      from { background-position: 0 0; }
      to { background-position: -32px 0; }
    }

    .loc-footer {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      background: rgba(15, 23, 42, 0.75);
      border: 1px solid rgba(59, 130, 246, 0.35);
      border-radius: 20px;
      padding: 12px 16px;
    }
    .coords-big { font-size: 1.35rem; font-weight: 800; color: #eff6ff; }
    .loc-meta { font-size: 0.88rem; color: #93c5fd; margin-top: 2px; }
    .map-btn {
      padding: 9px 15px;
      border-radius: 999px;
      background: #2563eb;
      color: #ffffff;
      font-weight: 700;
      font-size: 0.83rem;
      text-decoration: none;
      border: 1px solid #60a5fa;
    }
    .map-btn:hover { background: #1d4ed8; }

    /* Custom Bus Marker on Leaflet Map */
    .bus-marker-wrap {
      display: flex;
      align-items: center;
      justify-content: center;
      width: 46px;
      height: 46px;
      border-radius: 50%;
      background: rgba(245, 158, 11, 0.25);
      border: 2px solid #f59e0b;
      box-shadow: 0 0 16px rgba(245, 158, 11, 0.75);
      transition: transform 0.4s ease;
    }
    .bus-marker-wrap.moving { animation: busBounce 0.9s infinite alternate; }
    @keyframes busBounce {
      from { transform: translateY(0px) scale(1); }
      to { transform: translateY(-3px) scale(1.06); }
    }

    /* Right Column Stack */
    .right-column {
      display: flex;
      flex-direction: column;
      gap: 14px;
    }

    /* 2. BIG RFID CARD + REGISTRATION (Purple / Violet Theme) */
    .rfid-card {
      background: linear-gradient(155deg, #27133d 0%, #131127 100%);
      border: 2px solid #8b5cf6;
      border-radius: 26px;
      padding: 18px 20px;
      box-shadow: 0 12px 28px rgba(139, 92, 246, 0.2);
    }
    .rfid-card h2 {
      margin: 0 0 8px;
      font-size: 1.12rem;
      color: #c4b5fd;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .rfid-student { font-size: 1.8rem; font-weight: 800; color: #f5f3ff; margin: 2px 0; }
    .rfid-sub { color: #ddd6fe; font-size: 0.9rem; }
    .rfid-pill {
      display: inline-block;
      padding: 4px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      background: rgba(139, 92, 246, 0.28);
      color: #ede9fe;
      border: 1px solid rgba(167, 139, 250, 0.45);
      margin-top: 8px;
    }
    .log {
      list-style: none;
      padding: 0;
      margin: 10px 0 0;
      max-height: 95px;
      overflow-y: auto;
      background: rgba(15, 10, 30, 0.55);
      border-radius: 14px;
      border: 1px solid rgba(139, 92, 246, 0.25);
    }
    .log li {
      padding: 6px 11px;
      border-bottom: 1px solid rgba(139, 92, 246, 0.18);
      font-size: 0.82rem;
      color: #ede9fe;
    }
    .log li:last-child { border-bottom: none; }
    .log li span { color: #a78bfa; margin-right: 6px; font-weight: 600; }

    /* Student Registration Form inside RFID Section */
    .reg-box {
      margin-top: 12px;
      padding-top: 12px;
      border-top: 1px solid rgba(167, 139, 250, 0.28);
    }
    .reg-title {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
      font-size: 0.84rem;
      font-weight: 700;
      color: #ddd6fe;
    }
    .reg-grid {
      display: grid;
      grid-template-columns: 1fr 1.2fr 0.7fr auto;
      gap: 7px;
      align-items: center;
    }
    @media (max-width: 680px) {
      .reg-grid { grid-template-columns: 1fr 1fr; }
    }
    .reg-input {
      width: 100%;
      padding: 7px 10px;
      border-radius: 10px;
      border: 1px solid rgba(167, 139, 250, 0.45);
      background: rgba(15, 10, 30, 0.8);
      color: #f5f3ff;
      font-size: 0.82rem;
      outline: none;
    }
    .reg-input:focus { border-color: #c4b5fd; }
    .btn-grab {
      background: rgba(139, 92, 246, 0.28);
      border: 1px solid #a78bfa;
      color: #ede9fe;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.75rem;
      cursor: pointer;
    }
    .btn-grab:hover { background: rgba(139, 92, 246, 0.5); }
    .btn-save {
      background: #7c3aed;
      border: 1px solid #a78bfa;
      color: #ffffff;
      padding: 7px 14px;
      border-radius: 10px;
      font-size: 0.82rem;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
    }
    .btn-save:hover { background: #6d28d9; }

    .saved-chips {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 9px;
      max-height: 64px;
      overflow-y: auto;
    }
    .student-chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(46, 16, 101, 0.65);
      border: 1px solid rgba(167, 139, 250, 0.35);
      border-radius: 999px;
      padding: 3px 10px;
      font-size: 0.75rem;
      color: #ede9fe;
    }
    .chip-del {
      background: none;
      border: none;
      color: #fda4af;
      font-weight: 800;
      cursor: pointer;
      padding: 0 2px;
      font-size: 0.82rem;
    }

    /* 3. COMPACT SENSOR ROW (IR, Temperature, Gas — Each Different Color) */
    .mini-sensors {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 12px;
    }
    @media (max-width: 640px) {
      .mini-sensors { grid-template-columns: 1fr; }
    }

    .mini-card {
      border-radius: 20px;
      padding: 13px 14px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .mini-card h3 { margin: 0 0 6px; font-size: 0.84rem; font-weight: 700; letter-spacing: 0.2px; }
    .mini-val { font-size: 1.25rem; font-weight: 800; margin: 2px 0; }
    .mini-sub { font-size: 0.76rem; opacity: 0.88; }
    .mini-pill {
      display: inline-block;
      width: fit-content;
      margin-top: 8px;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.72rem;
      font-weight: 700;
    }

    /* IR Card — Rose / Pink Theme */
    .card-ir { background: linear-gradient(155deg, #331024 0%, #170d16 100%); border: 1.5px solid #ec4899; }
    .card-ir h3 { color: #f9a8d4; }
    .card-ir .mini-val { color: #fdf2f8; }
    .card-ir .mini-sub { color: #fbcfe8; }
    .card-ir .mini-pill { background: rgba(236, 72, 153, 0.22); color: #f9a8d4; border: 1px solid rgba(244, 114, 182, 0.4); }

    /* Temperature Card — Teal / Cyan Theme */
    .card-temp { background: linear-gradient(155deg, #0d3036 0%, #0b191e 100%); border: 1.5px solid #14b8a6; }
    .card-temp h3 { color: #5eead4; }
    .card-temp .mini-val { color: #f0fdfa; }
    .card-temp .mini-sub { color: #99f6e4; }
    .card-temp .mini-pill { background: rgba(20, 184, 166, 0.22); color: #5eead4; border: 1px solid rgba(45, 212, 191, 0.4); }

    /* Gas Card — Emerald Theme */
    .card-gas { background: linear-gradient(155deg, #102e22 0%, #0b1914 100%); border: 1.5px solid #10b981; }
    .card-gas h3 { color: #6ee7b7; }
    .card-gas .mini-val { color: #ecfdf5; }
    .card-gas .mini-sub { color: #a7f3d0; }
    .card-gas .mini-pill { background: rgba(16, 185, 129, 0.22); color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.4); }

    .mini-pill.danger {
      background: rgba(239, 68, 68, 0.3) !important;
      color: #fecaca !important;
      border-color: #ef4444 !important;
    }

    /* Demo Test Bar */
    .demo-bar {
      margin-top: 16px;
      background: #111827;
      border: 1px solid #334155;
      border-radius: 20px;
      padding: 12px 18px;
      display: flex;
      flex-wrap: wrap;
      gap: 9px;
      align-items: center;
    }
    .demo-bar button {
      background: #1e293b;
      color: #f8fafc;
      border: 1px solid #475569;
      padding: 7px 13px;
      border-radius: 999px;
      cursor: pointer;
      font-size: 0.82rem;
      font-weight: 600;
    }
    .demo-bar button:hover { border-color: #fbbf24; color: #fbbf24; }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <h1>SMART SARTHI — School Bus Safety System</h1>
      <p>ESP32 Live Telemetry • Last Update: <span id="last_updated">--:--:--</span></p>
    </div>
    <div class="badges">
      <div id="link_badge" class="badge ok">Wi-Fi Hotspot Link</div>
      <div id="buzzer_badge" class="badge ok">Buzzer: OFF</div>
    </div>
  </div>

  <div class="dashboard-layout">
    <!-- BIG ROUNDED LOCATION CARD WITH LIVE BUS MAP -->
    <div class="location-card">
      <div class="loc-header">
        <h2>Live Bus Location (NEO-6M GPS)</h2>
        <div class="live-bus-tag">
          <span id="live_dot" class="live-dot"></span>
          <span id="bus_live_text">BUS ONLINE TRACKING</span>
        </div>
      </div>

      <div class="map-shell">
        <div id="bus_map"></div>
        <div id="radar_fallback" class="radar-fallback">
          <div style="font-size:2.4rem;">🚌</div>
          <div style="font-weight:700; margin-top:6px;">Smart Sarthi Live Bus Tracker</div>
          <div id="fallback_coords" style="font-size:0.85rem; margin-top:4px;">26.9124, 75.7873</div>
          <div class="road-line"></div>
        </div>
      </div>

      <div class="loc-footer">
        <div>
          <div id="coords" class="coords-big">26.9124, 75.7873</div>
          <div class="loc-meta">
            Speed: <strong id="speed_kmph">0.0</strong> km/h • Satellites: <strong id="satellites">0</strong>
          </div>
        </div>
        <a id="maps_link" href="https://maps.google.com/?q=26.9124,75.7873" target="_blank" class="map-btn">
          Open Google Maps
        </a>
      </div>
    </div>

    <!-- RIGHT COLUMN: BIG RFID CARD + COMPACT IR, TEMP & GAS CARDS -->
    <div class="right-column">
      <div class="rfid-card">
        <h2>
          <span>RFID Entry, Drop & Attendance</span>
          <span style="font-size:0.8rem; color:#a78bfa;">Student Tracker</span>
        </h2>
        <div id="student_name" class="rfid-student">Waiting for Scan</div>
        <div class="rfid-sub">UID: <strong id="rfid_uid">-</strong> • Class: <strong id="student_class">-</strong></div>
        <div id="rfid_event" class="rfid-pill">IDLE</div>
        <ul id="parent_alerts" class="log"></ul>

        <!-- REGISTER / EDIT STUDENT DIRECTLY FROM GUI -->
        <div class="reg-box">
          <div class="reg-title">
            <span>Add / Update Student Card (Saved Permanently)</span>
            <button type="button" class="btn-grab" onclick="useScannedUid()">Use Scanned UID</button>
          </div>
          <div class="reg-grid">
            <input id="inp_uid" class="reg-input" type="text" placeholder="UID (e.g. C3DBF705)" />
            <input id="inp_name" class="reg-input" type="text" placeholder="Student Name" />
            <input id="inp_class" class="reg-input" type="text" placeholder="Class (5-A)" />
            <button type="button" class="btn-save" onclick="saveStudent()">Save</button>
          </div>
          <div id="saved_students_list" class="saved-chips"></div>
        </div>
      </div>

      <div class="mini-sensors">
        <div class="mini-card card-ir">
          <h3>IR Cabin Motion</h3>
          <div id="ir_status" class="mini-val">Clear</div>
          <div class="mini-sub">Passenger check</div>
          <div id="ir_pill" class="mini-pill">NO MOTION</div>
        </div>

        <div class="mini-card card-temp">
          <h3>Temp & Humidity</h3>
          <div id="temp_c" class="mini-val">--.- °C</div>
          <div class="mini-sub">Humidity: <span id="humidity">--.-%</span></div>
          <div id="climate_pill" class="mini-pill">CLIMATE</div>
        </div>

        <div class="mini-card card-gas">
          <h3>Gas / Air Sensor</h3>
          <div id="gas_raw" class="mini-val">0</div>
          <div class="mini-sub">Cabin air ADC</div>
          <div id="gas_pill" class="mini-pill">NORMAL</div>
        </div>
      </div>
    </div>
  </div>

  <div class="demo-bar">
    <strong style="color:#fbbf24; font-size:0.88rem;">Demo Test Triggers:</strong>
    <button onclick="sim({rfid_uid:'C3DBF705', rfid_event:'BUS_BOARDED'})">Simulate Boarded</button>
    <button onclick="sim({rfid_uid:'C3DBF705', rfid_event:'BUS_DROPPED'})">Simulate Dropped</button>
    <button onclick="sim({rfid_uid:'F9843207', rfid_event:'SCHOOL_ATTENDANCE'})">Simulate Attendance</button>
    <button onclick="sim({ir_motion:true, buzzer_active:true})">Simulate IR Alert</button>
    <button onclick="sim({gas_raw:2450, gas_alert:true, buzzer_active:true})">Simulate Gas Alert</button>
    <button onclick="sim({ir_motion:false, gas_raw:420, gas_alert:false, buzzer_active:false})">Reset Alerts</button>
  </div>

  <script>
    let map = null;
    let busMarker = null;
    let routeLine = null;
    let pathPoints = [];
    let lastUpdateSeen = "--:--:--";
    let staleCounter = 0;
    let latestScannedUid = "";

    function initMap() {
      if (typeof L === 'undefined') {
        document.getElementById('bus_map').style.display = 'none';
        document.getElementById('radar_fallback').style.display = 'flex';
        return;
      }

      map = L.map('bus_map', { zoomControl: true }).setView([26.9124, 75.7873], 16);

      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '© OpenStreetMap'
      }).addTo(map);

      const busSvgIcon = L.divIcon({
        className: '',
        html: `
          <div id="bus_icon_box" class="bus-marker-wrap moving" title="Smart Sarthi Bus">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
              <rect x="3" y="4" width="18" height="13" rx="3" fill="#f59e0b" stroke="#111827" stroke-width="1.6"/>
              <rect x="5" y="6.5" width="14" height="5" rx="1" fill="#e0f2fe"/>
              <circle cx="7.5" cy="17.5" r="2.2" fill="#111827" stroke="#f8fafc" stroke-width="1.2"/>
              <circle cx="16.5" cy="17.5" r="2.2" fill="#111827" stroke="#f8fafc" stroke-width="1.2"/>
            </svg>
          </div>
        `,
        iconSize: [46, 46],
        iconAnchor: [23, 23]
      });

      busMarker = L.marker([26.9124, 75.7873], { icon: busSvgIcon }).addTo(map);
      routeLine = L.polyline([], { color: '#38bdf8', weight: 4, opacity: 0.85 }).addTo(map);
    }

    function useScannedUid() {
      if (latestScannedUid && latestScannedUid !== "-") {
        document.getElementById('inp_uid').value = latestScannedUid;
        document.getElementById('inp_name').focus();
      } else {
        alert("Pehle koi RFID card scan karein ya manually UID type karein.");
      }
    }

    async function loadStudentsList() {
      const res = await fetch('/api/students');
      const students = await res.json();
      const box = document.getElementById('saved_students_list');
      const entries = Object.entries(students);
      if (entries.length === 0) {
        box.innerHTML = '<span style="font-size:0.76rem; color:#a78bfa;">No saved students yet.</span>';
        return;
      }
      box.innerHTML = entries.map(([uid, info]) => `
        <span class="student-chip">
          <strong>${info.name}</strong> (${info.class}) • ${uid}
          <button type="button" class="chip-del" title="Remove" onclick="deleteStudent('${uid}')">×</button>
        </span>
      `).join('');
    }

    async function saveStudent() {
      const uid = document.getElementById('inp_uid').value.trim().toUpperCase();
      const name = document.getElementById('inp_name').value.trim();
      const studentClass = document.getElementById('inp_class').value.trim() || "General";

      if (!uid || !name) {
        alert("Please enter both UID and Student Name.");
        return;
      }

      await fetch('/api/students', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ uid: uid, name: name, class: studentClass })
      });

      document.getElementById('inp_uid').value = '';
      document.getElementById('inp_name').value = '';
      document.getElementById('inp_class').value = '';
      await loadStudentsList();
      refresh();
    }

    async function deleteStudent(uid) {
      await fetch(`/api/students/${encodeURIComponent(uid)}`, { method: 'DELETE' });
      await loadStudentsList();
      refresh();
    }

    async function refresh() {
      try {
        const res = await fetch('/api/state');
        const d = await res.json();

        if (d.last_updated !== "--:--:--" && d.last_updated !== lastUpdateSeen) {
          lastUpdateSeen = d.last_updated;
          staleCounter = 0;
        } else {
          staleCounter++;
        }

        const isOnline = d.last_updated !== "--:--:--" && staleCounter < 5;
        const liveDot = document.getElementById('live_dot');
        const liveText = document.getElementById('bus_live_text');
        const linkBadge = document.getElementById('link_badge');
        const iconBox = document.getElementById('bus_icon_box');

        if (isOnline) {
          liveDot.className = 'live-dot';
          liveText.textContent = d.speed_kmph > 1.0 ? 'BUS MOVING LIVE' : 'BUS ONLINE';
          linkBadge.textContent = 'Wi-Fi Hotspot: LIVE';
          linkBadge.className = 'badge ok';
          if (iconBox) iconBox.classList.add('moving');
        } else {
          liveDot.className = 'live-dot idle';
          liveText.textContent = 'WAITING FOR ESP32';
          linkBadge.textContent = 'Wi-Fi Hotspot: IDLE';
          linkBadge.className = 'badge offline';
          if (iconBox) iconBox.classList.remove('moving');
        }

        latestScannedUid = d.rfid_uid;
        document.getElementById('last_updated').textContent = d.last_updated;
        document.getElementById('student_name').textContent = d.student_name;
        document.getElementById('student_class').textContent = d.student_class;
        document.getElementById('rfid_uid').textContent = d.rfid_uid;
        document.getElementById('rfid_event').textContent = d.rfid_event;

        const bBadge = document.getElementById('buzzer_badge');
        if (d.buzzer_active) {
          bBadge.textContent = 'Buzzer: ALARM ON';
          bBadge.className = 'badge alert';
        } else {
          bBadge.textContent = 'Buzzer: OFF';
          bBadge.className = 'badge ok';
        }

        const irStatus = document.getElementById('ir_status');
        const irPill = document.getElementById('ir_pill');
        if (d.ir_motion) {
          irStatus.textContent = 'Motion!';
          irPill.textContent = 'CHECK CABIN';
          irPill.className = 'mini-pill danger';
        } else {
          irStatus.textContent = 'Clear';
          irPill.textContent = 'NO MOTION';
          irPill.className = 'mini-pill';
        }

        document.getElementById('gas_raw').textContent = d.gas_raw;
        const gasPill = document.getElementById('gas_pill');
        if (d.gas_alert) {
          gasPill.textContent = 'GAS ALERT';
          gasPill.className = 'mini-pill danger';
        } else {
          gasPill.textContent = 'NORMAL';
          gasPill.className = 'mini-pill';
        }

        document.getElementById('temp_c').textContent = d.temp_c.toFixed(1) + ' °C';
        document.getElementById('humidity').textContent = d.humidity.toFixed(1) + '%';

        const lat = Number(d.lat);
        const lng = Number(d.lng);
        document.getElementById('coords').textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
        document.getElementById('fallback_coords').textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
        document.getElementById('speed_kmph').textContent = Number(d.speed_kmph).toFixed(1);
        document.getElementById('satellites').textContent = d.satellites;
        document.getElementById('maps_link').href = `https://maps.google.com/?q=${lat},${lng}`;

        if (map && busMarker) {
          const newLatLng = [lat, lng];
          busMarker.setLatLng(newLatLng);
          map.panTo(newLatLng, { animate: true });

          const lastPt = pathPoints[pathPoints.length - 1];
          if (!lastPt || Math.abs(lastPt[0] - lat) > 0.00002 || Math.abs(lastPt[1] - lng) > 0.00002) {
            pathPoints.push(newLatLng);
            if (pathPoints.length > 60) pathPoints.shift();
            routeLine.setLatLngs(pathPoints);
          }
        }

        const list = document.getElementById('parent_alerts');
        list.innerHTML = d.parent_alerts.map(a => `<li><span>[${a.time}]</span>${a.message}</li>`).join('');
      } catch (err) {
        console.error(err);
      }
    }

    async function sim(payload) {
      await fetch('/api/telemetry', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      refresh();
    }

    initMap();
    loadStudentsList();
    setInterval(refresh, 1500);
    refresh();
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/state")
def get_state():
    return jsonify(state)


@app.route("/api/students", methods=["GET"])
def api_get_students():
    return jsonify(STUDENT_MAP)


@app.route("/api/students", methods=["POST"])
def api_add_student():
    data = request.get_json(force=True, silent=True) or {}
    uid = str(data.get("uid", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    student_class = str(data.get("class", "General")).strip() or "General"

    if not uid or not name:
        return jsonify({"error": "UID and Name are required"}), 400

    STUDENT_MAP[uid] = {
        "name": name,
        "class": student_class,
        "parent_phone": "Registered Parent",
    }
    save_students(STUDENT_MAP)

    if state["rfid_uid"] == uid:
        state["student_name"] = name
        state["student_class"] = student_class

    return jsonify({"status": "saved", "uid": uid, "student": STUDENT_MAP[uid]}), 200


@app.route("/api/students/<uid>", methods=["DELETE"])
def api_delete_student(uid):
    clean_uid = uid.strip().upper()
    if clean_uid in STUDENT_MAP:
        del STUDENT_MAP[clean_uid]
        save_students(STUDENT_MAP)
    return jsonify({"status": "deleted", "uid": clean_uid}), 200


@app.route("/api/telemetry", methods=["POST"])
def telemetry():
    data = request.get_json(force=True, silent=True) or {}
    state["last_updated"] = datetime.now().strftime("%H:%M:%S")

    for key in [
        "rfid_uid", "rfid_event", "ir_motion", "gas_raw", "gas_alert",
        "temp_c", "humidity", "lat", "lng", "speed_kmph", "satellites", "buzzer_active"
    ]:
        if key in data:
            state[key] = data[key]

    process_rfid_event(state["rfid_uid"], state["rfid_event"])
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)