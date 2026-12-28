import io
import json
import ssl
from collections import deque
from datetime import datetime

import pandas as pd
import paho.mqtt.client as mqtt
import plotly.graph_objects as go
import streamlit as st

# ==========================================
# 1. KONFIGURASI HALAMAN & TEMA DARK-MODE
# ==========================================
st.set_page_config(
    page_title="Dual Monitoring Power Meter (MQTT)",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .stApp { background-color: #0e1117; color: #fafafa; }
    .status-badge {
        display: inline-block;
        padding: 6px 14px;
        border-radius: 20px;
        font-size: 0.85rem;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 2. KONFIGURASI MQTT EMQX CLOUD
# ==========================================
BROKER = "vfa1f421.aka.ap-southeast-1.emqxsl.com"
PORT = 8883
USERNAME = "Powermeter"
PASSWORD = "sorryye"
TOPIC_SUB = "polines/powermeter/#"

# Penyimpanan bersama di memori (thread-safe untuk Streamlit fragment)
@st.cache_resource
def get_mqtt_store():
    return {
        "connected": False,
        "pm2200": {"V": None, "A": None, "Hz": None, "kW": None, "kWh": None, "ts": "-"},
        "ax9l": {"V": None, "A": None, "Hz": None, "kW": None, "kWh": None, "ts": "-"},
        "log_data": deque(maxlen=1000)  # Simpan hingga 1000 baris untuk ekspor Excel
    }

@st.cache_resource
def start_mqtt_client(_store):
    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            _store["connected"] = True
            client.subscribe(TOPIC_SUB)
        else:
            _store["connected"] = False

    def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
        _store["connected"] = False

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            now_full = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            now_time = datetime.now().strftime("%H:%M:%S")

            if "pm2200" in msg.topic:
                key = "pm2200"
            elif "ax9l" in msg.topic:
                key = "ax9l"
            else:
                return

            # Fleksibel baca key simulasi maupun key RS485 asli
            v = payload.get("tegangan", payload.get("V"))
            a = payload.get("arus", payload.get("A"))
            hz = payload.get("frekuensi", payload.get("Hz"))
            kw = payload.get("daya", payload.get("daya_aktif", payload.get("kW")))
            kwh = payload.get("energi", payload.get("kWh"))

            _store[key] = {
                "V": round(float(v), 2) if v is not None else None,
                "A": round(float(a), 2) if a is not None else None,
                "Hz": round(float(hz), 2) if hz is not None else None,
                "kW": round(float(kw), 2) if kw is not None else None,
                "kWh": round(float(kwh), 2) if kwh is not None else None,
                "ts": now_time
            }

            pm = _store["pm2200"]
            ax = _store["ax9l"]
            _store["log_data"].append({
                "Timestamp": now_full,
                "Waktu": now_time,
                "PM_Tegangan (V)": pm["V"],
                "PM_Arus (A)": pm["A"],
                "PM_Frekuensi (Hz)": pm["Hz"],
                "PM_Daya (kW)": pm["kW"],
                "PM_Energi (kWh)": pm["kWh"],
                "AX_Tegangan (V)": ax["V"],
                "AX_Arus (A)": ax["A"],
                "AX_Frekuensi (Hz)": ax["Hz"],
                "AX_Daya (kW)": ax["kW"],
                "AX_Energi (kWh)": ax["kWh"]
            })
        except Exception:
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(USERNAME, PASSWORD)
    client.tls_set(tls_version=ssl.PROTOCOL_TLSv1_2)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect_async(BROKER, PORT, 60)
    client.loop_start()
    return client

store = get_mqtt_store()
start_mqtt_client(store)

# ==========================================
# 3. FUNGSI GAUGE, GRAFIK ANTI-KEDIP & EXCEL
# ==========================================
def bikin_gauge(nilai, min_val, max_val, unit, warna):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=nilai if nilai is not None else 0.0,
        number={"suffix": f" {unit}", "font": {"size": 18, "color": "#fafafa"}, "valueformat": ".2f"},
        gauge={
            "axis": {"range": [min_val, max_val], "tickwidth": 1, "tickcolor": "#8b949e"},
            "bar": {"color": warna},
            "bgcolor": "#161b22",
            "borderwidth": 1,
            "bordercolor": "#30363d",
        }
    ))
    fig.update_layout(
        height=135,
        margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)"
    )
    return fig

def bikin_chart_tren(df, kolom, judul, unit, warna):
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["Waktu"],
        y=df[kolom],
        mode="lines+markers",
        line=dict(color=warna, width=2),
        marker=dict(size=4),
        name=judul
    ))
    fig.update_layout(
        height=155,
        margin=dict(l=15, r=15, t=28, b=15),
        title=dict(text=f"📈 {judul} ({unit})", font=dict(size=12, color="#e6edf3")),
        uirevision="tetap",
        xaxis=dict(showgrid=False, tickangle=0, nticks=4, tickfont=dict(size=9, color="#8b949e")),
        yaxis=dict(showgrid=True, gridcolor="#21262d", autorange=True, tickfont=dict(size=9, color="#8b949e"), tickformat=".2f"),
        paper_bgcolor="#161b22",
        plot_bgcolor="#0d1117"
    )
    return fig

def buat_file_excel(df):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Komparasi_Meter")
    return output.getvalue()

# ==========================================
# 4. HEADER UTAMA
# ==========================================
col_h1, col_h2 = st.columns([3, 1])
with col_h1:
    st.title("⚡ Dual Monitoring Power Meter (MQTT) ⚡")
    st.caption(f"Broker: `{BROKER}` | Topik: `{TOPIC_SUB}` | Schneider PM2200 & Renatta AX9L")
with col_h2:
    st.write("")
    if store["connected"]:
        st.markdown('<span class="status-badge" style="background:#238636;color:white;">● MQTT CONNECTED</span>', unsafe_allow_html=True)
    else:
        st.markdown('<span class="status-badge" style="background:#da3633;color:white;">● DISCONNECTED</span>', unsafe_allow_html=True)

st.divider()

# ==========================================
# 5. CONTAINER MONITORING REAL-TIME (2 DETIK)
# ==========================================
@st.fragment(run_every="2s")
def render_live_monitoring():
    data_pm = store["pm2200"]
    data_ax = store["ax9l"]

    log_list = list(store["log_data"])
    total_data = len(log_list)
    df_recent = pd.DataFrame(log_list[-20:]) if total_data > 0 else pd.DataFrame()
    waktu_lengkap = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    col_kiri, col_kanan = st.columns(2)

    # ----------------------------------------------------
    # SISI KIRI: SCHNEIDER PM2200
    # ----------------------------------------------------
    with col_kiri:
        st.subheader("🔵 Schneider PM2200")

        g1, g2 = st.columns(2)
        with g1:
            st.caption("Meteran Tegangan (V)")
            st.plotly_chart(bikin_gauge(data_pm["V"], 0, 250, "V", "#1f77b4"), use_container_width=True, config={"staticPlot": True})
        with g2:
            st.caption("Meteran Arus (A)")
            st.plotly_chart(bikin_gauge(data_pm["A"], 0, 5, "A", "#1f77b4"), use_container_width=True, config={"staticPlot": True})

        g3, g4 = st.columns(2)
        with g3:
            st.caption("Meteran Frekuensi (Hz)")
            st.plotly_chart(bikin_gauge(data_pm["Hz"], 45, 55, "Hz", "#1f77b4"), use_container_width=True, config={"staticPlot": True})
        with g4:
            st.caption("Meteran Energi (kWh)")
            st.plotly_chart(bikin_gauge(data_pm["kWh"], 0, 100, "kWh", "#1f77b4"), use_container_width=True, config={"staticPlot": True})

        pm_kw_txt = f"{data_pm['kW']:.2f} kW" if data_pm["kW"] is not None else "Menunggu data..."
        st.metric("Total Daya Aktif", pm_kw_txt, help=f"Update terakhir: {data_pm['ts']}")

        if not df_recent.empty:
            c1, c2 = st.columns(2)
            with c1:
                st.plotly_chart(bikin_chart_tren(df_recent, "PM_Tegangan (V)", "Tren Tegangan", "V", "#1f77b4"), use_container_width=True, config={"staticPlot": True})
            with c2:
                st.plotly_chart(bikin_chart_tren(df_recent, "PM_Arus (A)", "Tren Arus", "A", "#1f77b4"), use_container_width=True, config={"staticPlot": True})

            c3, c4 = st.columns(2)
            with c3:
                st.plotly_chart(bikin_chart_tren(df_recent, "PM_Frekuensi (Hz)", "Tren Frekuensi", "Hz", "#1f77b4"), use_container_width=True, config={"staticPlot": True})
            with c4:
                st.plotly_chart(bikin_chart_tren(df_recent, "PM_Energi (kWh)", "Tren Energi", "kWh", "#1f77b4"), use_container_width=True, config={"staticPlot": True})

    # ----------------------------------------------------
    # SISI KANAN: RENATTA AX9L
    # ----------------------------------------------------
    with col_kanan:
        st.subheader("🟠 Renatta AX9L")

        g5, g6 = st.columns(2)
        with g5:
            st.caption("Meteran Tegangan (V)")
            st.plotly_chart(bikin_gauge(data_ax["V"], 0, 250, "V", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})
        with g6:
            st.caption("Meteran Arus (A)")
            st.plotly_chart(bikin_gauge(data_ax["A"], 0, 5, "A", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})

        g7, g8 = st.columns(2)
        with g7:
            st.caption("Meteran Frekuensi (Hz)")
            st.plotly_chart(bikin_gauge(data_ax["Hz"], 45, 55, "Hz", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})
        with g8:
            st.caption("Meteran Energi (kWh)")
            st.plotly_chart(bikin_gauge(data_ax["kWh"], 0, 100, "kWh", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})

        ax_kw_txt = f"{data_ax['kW']:.2f} kW" if data_ax["kW"] is not None else "Menunggu data..."
        st.metric("Total Daya Aktif", ax_kw_txt, help=f"Update terakhir: {data_ax['ts']}")

        if not df_recent.empty:
            c5, c6 = st.columns(2)
            with c5:
                st.plotly_chart(bikin_chart_tren(df_recent, "AX_Tegangan (V)", "Tren Tegangan", "V", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})
            with c6:
                st.plotly_chart(bikin_chart_tren(df_recent, "AX_Arus (A)", "Tren Arus", "A", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})

            c7, c8 = st.columns(2)
            with c7:
                st.plotly_chart(bikin_chart_tren(df_recent, "AX_Frekuensi (Hz)", "Tren Frekuensi", "Hz", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})
            with c8:
                st.plotly_chart(bikin_chart_tren(df_recent, "AX_Energi (kWh)", "Tren Energi", "kWh", "#ff7f0e"), use_container_width=True, config={"staticPlot": True})

    st.divider()

    # ----------------------------------------------------
    # BAGIAN BAWAH: STATUS, EKSPOR EXCEL & TABEL LOG
    # ----------------------------------------------------
    st.subheader("📁 Rekaman Data & Ekspor Excel")
    col_stat, col_btn = st.columns([3, 1])
    with col_stat:
        st.markdown(f"Status: **Aktif Merekam** | Total Data: **{total_data} baris** | Update Terakhir: **{waktu_lengkap}**")
    with col_btn:
        if total_data > 0:
            df_export = pd.DataFrame(log_list).drop(columns=["Waktu"], errors="ignore")
            excel_bytes = buat_file_excel(df_export)
            st.download_button(
                label=f"📊 Unduh Excel ({total_data} Data)",
                data=excel_bytes,
                file_name=f"log_komparasi_meter_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
        else:
            st.button("📊 Unduh Excel (0 Data)", disabled=True, use_container_width=True)

    if total_data > 0:
        df_preview = pd.DataFrame(log_list[-5:]).drop(columns=["Waktu"], errors="ignore")
        st.dataframe(df_preview, use_container_width=True)

render_live_monitoring()
