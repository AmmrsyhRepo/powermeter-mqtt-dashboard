import streamlit as st
import paho.mqtt.client as mqtt
import plotly.graph_objects as go
import pandas as pd
import json
import ssl
import io
import threading
from datetime import datetime
from collections import deque

# ================= KONFIGURASI HALAMAN =================
st.set_page_config(
    page_title="Dual Monitoring Power Meter (MQTT)",
    page_icon="⚡",
    layout="wide"
)

# ================= KONFIGURASI EMQX CLOUD =================
BROKER = "vfa1f421.aka.ap-southeast-1.emqxsl.com"
PORT = 8883
USERNAME = "Powermeter"
PASSWORD = "sorryye"
TOPIC = "polines/powermeter/#"

MAX_POINTS = 30

# ================= PENYIMPANAN DATA THREAD-SAFE =================
@st.cache_resource
def get_mqtt_store():
    store = {
        "connected": False,
        "pm2200": {"V": 0.0, "A": 0.0, "Hz": 0.0, "kW": 0.0, "kWh": 0.0},
        "ax9l": {"V": 0.0, "A": 0.0, "Hz": 0.0, "kW": 0.0, "kWh": 0.0},
        "hist_pm": deque(maxlen=MAX_POINTS),
        "hist_ax": deque(maxlen=MAX_POINTS),
        "lock": threading.Lock()
    }

    def on_connect(client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            store["connected"] = True
            client.subscribe(TOPIC)
        else:
            store["connected"] = False

    def on_disconnect(client, userdata, flags, reason_code, properties=None):
        store["connected"] = False

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
            now_str = datetime.now().strftime("%H:%M:%S")
            with store["lock"]:
                if "pm2200" in msg.topic:
                    store["pm2200"] = {
                        "V": float(payload.get("V", 0.0)),
                        "A": float(payload.get("A", 0.0)),
                        "Hz": float(payload.get("Hz", 0.0)),
                        "kW": float(payload.get("kW", 0.0)),
                        "kWh": float(payload.get("kWh", 0.0)),
                    }
                    store["hist_pm"].append({"Waktu": now_str, **store["pm2200"]})
                elif "ax9l" in msg.topic:
                    store["ax9l"] = {
                        "V": float(payload.get("V", 0.0)),
                        "A": float(payload.get("A", 0.0)),
                        "Hz": float(payload.get("Hz", 0.0)),
                        "kW": float(payload.get("kW", 0.0)),
                        "kWh": float(payload.get("kWh", 0.0)),
                    }
                    store["hist_ax"].append({"Waktu": now_str, **store["ax9l"]})
        except Exception:
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(USERNAME, PASSWORD)
    client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    try:
        client.connect_async(BROKER, PORT, keepalive=60)
        client.loop_start()
    except Exception:
        store["connected"] = False

    return store

store = get_mqtt_store()

# ================= FUNGSI BANTU GRAFIK & GAUGE =================
def make_gauge(title, value, unit, min_val, max_val, bar_color):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": f" {unit}", "valueformat": ".2f", "font": {"size": 22, "color": "white"}},
        title={"text": title, "font": {"size": 14, "color": "#cccccc"}},
        gauge={
            "axis": {"range": [min_val, max_val], "tickcolor": "#888888"},
            "bar": {"color": bar_color},
            "bgcolor": "#262730",
            "borderwidth": 0,
        }
    ))
    fig.update_layout(
        height=200,
        margin=dict(l=15, r=15, t=35, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": "white"},
        transition={"duration": 0}
    )
    return fig

def make_trend(df, col_name, title, color):
    fig = go.Figure()
    if not df.empty:
        fig.add_trace(go.Scatter(
            x=df["Waktu"],
            y=df[col_name],
            mode="lines+markers",
            line=dict(color=color, width=2),
            marker=dict(size=4)
        ))
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="#cccccc")),
        height=180,
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#161a24",
        xaxis=dict(showgrid=False, tickfont=dict(size=9, color="#888888")),
        yaxis=dict(showgrid=True, gridcolor="#2b303a", tickfont=dict(size=9, color="#888888")),
        transition={"duration": 0}
    )
    return fig

def to_excel_bytes(df_pm, df_ax):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_pm.to_excel(writer, index=False, sheet_name="PM2200")
        df_ax.to_excel(writer, index=False, sheet_name="AX9L")
    return output.getvalue()

# ================= BAGIAN STATIS (TIDAK PERNAH KEDIP) =================
st.title("⚡ Dual Monitoring Power Meter (MQTT) ⚡")
st.caption(f"Broker: `{BROKER}` | Topik: `{TOPIC}` | Schneider PM2200 & Renatta AX9L")

# ================= FRAGMENT LIVE UPDATE (TIAP 2 DETIK) =================
@st.fragment(run_every=2)
def live_dashboard():
    with store["lock"]:
        connected = store["connected"]
        pm = store["pm2200"].copy()
        ax = store["ax9l"].copy()
        df_pm = pd.DataFrame(list(store["hist_pm"]))
        df_ax = pd.DataFrame(list(store["hist_ax"]))

    # Indikator Status Koneksi
    if connected:
        st.markdown(
            '<div style="display:inline-block;padding:6px 14px;border-radius:20px;'
            'background:#155724;color:#d4edda;font-weight:bold;font-size:13px;">'
            '● CONNECTED</div>',
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            '<div style="display:inline-block;padding:6px 14px;border-radius:20px;'
            'background:#721c24;color:#f8d7da;font-weight:bold;font-size:13px;">'
            '● DISCONNECTED</div>',
            unsafe_allow_html=True
        )

    st.divider()

    col_pm, col_ax = st.columns(2)

    # ---------- KOLOM KIRI: SCHNEIDER PM2200 ----------
    with col_pm:
        st.subheader("🔵 Schneider PM2200")
        g1, g2 = st.columns(2)
        with g1:
            st.plotly_chart(make_gauge("Meteran Tegangan (V)", pm["V"], "V", 0, 260, "#2196F3"), use_container_width=True, key="pm_v")
            st.plotly_chart(make_gauge("Meteran Frekuensi (Hz)", pm["Hz"], "Hz", 45, 55, "#2196F3"), use_container_width=True, key="pm_hz")
        with g2:
            st.plotly_chart(make_gauge("Meteran Arus (A)", pm["A"], "A", 0, 5, "#2196F3"), use_container_width=True, key="pm_a")
            st.plotly_chart(make_gauge("Meteran Energi (kWh)", pm["kWh"], "kWh", 0, 100, "#2196F3"), use_container_width=True, key="pm_kwh")

        st.metric("Total Daya Aktif", f"{pm['kW']:.2f} kW")

        t1, t2 = st.columns(2)
        with t1:
            st.plotly_chart(make_trend(df_pm, "V", "📈 Tren Tegangan (V)", "#2196F3"), use_container_width=True, key="tr_pm_v")
            st.plotly_chart(make_trend(df_pm, "Hz", "📈 Tren Frekuensi (Hz)", "#2196F3"), use_container_width=True, key="tr_pm_hz")
        with t2:
            st.plotly_chart(make_trend(df_pm, "A", "📈 Tren Arus (A)", "#2196F3"), use_container_width=True, key="tr_pm_a")
            st.plotly_chart(make_trend(df_pm, "kW", "📈 Tren Daya Aktif (kW)", "#2196F3"), use_container_width=True, key="tr_pm_kw")

    # ---------- KOLOM KANAN: RENATTA AX9L ----------
    with col_ax:
        st.subheader("🟠 Renatta AX9L")
        g3, g4 = st.columns(2)
        with g3:
            st.plotly_chart(make_gauge("Meteran Tegangan (V)", ax["V"], "V", 0, 260, "#FF9800"), use_container_width=True, key="ax_v")
            st.plotly_chart(make_gauge("Meteran Frekuensi (Hz)", ax["Hz"], "Hz", 45, 55, "#FF9800"), use_container_width=True, key="ax_hz")
        with g4:
            st.plotly_chart(make_gauge("Meteran Arus (A)", ax["A"], "A", 0, 5, "#FF9800"), use_container_width=True, key="ax_a")
            st.plotly_chart(make_gauge("Meteran Energi (kWh)", ax["kWh"], "kWh", 0, 100, "#FF9800"), use_container_width=True, key="ax_kwh")

        st.metric("Total Daya Aktif", f"{ax['kW']:.2f} kW")

        t3, t4 = st.columns(2)
        with t3:
            st.plotly_chart(make_trend(df_ax, "V", "📈 Tren Tegangan (V)", "#FF9800"), use_container_width=True, key="tr_ax_v")
            st.plotly_chart(make_trend(df_ax, "Hz", "📈 Tren Frekuensi (Hz)", "#FF9800"), use_container_width=True, key="tr_ax_hz")
        with t4:
            st.plotly_chart(make_trend(df_ax, "A", "📈 Tren Arus (A)", "#FF9800"), use_container_width=True, key="tr_ax_a")
            st.plotly_chart(make_trend(df_ax, "kW", "📈 Tren Daya Aktif (kW)", "#FF9800"), use_container_width=True, key="tr_ax_kw")

live_dashboard()

# ================= TOMBOL EXPORT EXCEL (STATIS) =================
st.divider()
with store["lock"]:
    df_pm_exp = pd.DataFrame(list(store["hist_pm"]))
    df_ax_exp = pd.DataFrame(list(store["hist_ax"]))

if not df_pm_exp.empty or not df_ax_exp.empty:
    st.download_button(
        label="📥 Download Log Data (.xlsx)",
        data=to_excel_bytes(df_pm_exp, df_ax_exp),
        file_name=f"log_powermeter_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
