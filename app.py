#!/usr/bin/env python3
"""
Serveur Flask + SocketIO pour contrôle ETO via Web
Intégration complète Dynamixel + Arduino
"""

import threading
import time
from flask import Flask, render_template
from flask_socketio import SocketIO, emit
import serial

try:
    from dynamixel_sdk import *
    SDK_OK = True
except ImportError:
    SDK_OK = False
    print("⚠️  dynamixel_sdk non trouvé - Mode simulation activé")

# ══════════════════════════════════════════════════════════════════
# CONFIG
# ══════════════════════════════════════════════════════════════════
PROTOCOL = 2.0

ADDR_TORQUE_ENABLE  = 64
ADDR_OPERATING_MODE = 11
ADDR_PROFILE_ACCEL  = 108
ADDR_PROFILE_VEL    = 112
ADDR_GOAL_POSITION  = 116
ADDR_PRESENT_POS    = 132
ADDR_PRESENT_TEMP   = 146
ADDR_PRESENT_LOAD   = 126

PROFILE_VEL   = 15
PROFILE_ACCEL = 8
MODE_POSITION = 3   # Tous les moteurs en mode POSITION

# Arduino : incrément angulaire par tick bouton maintenu
ARDUINO_STEP    = 1.5   # degrés par tick
ARDUINO_TICK_MS = 50    # ms entre chaque tick (maintien bouton)


# ══════════════════════════════════════════════════════════════════
# CLASSES HARDWARE
# ══════════════════════════════════════════════════════════════════
class DynamixelBus:
    def __init__(self):
        self.ph = self.pkh = None
        self.connected = False
        self.sim = not SDK_OK
        self._pos = {3: 2048, 4: 2048}

    def connect(self, port, baud):
        if self.sim:
            self.connected = True
            return True, "Mode Simulation"
        try:
            self.ph  = PortHandler(port)
            self.pkh = PacketHandler(PROTOCOL)
            if not self.ph.openPort():
                return False, f"Impossible d'ouvrir {port}"
            if not self.ph.setBaudRate(baud):
                return False, "Baudrate refusé"
            self.connected = True
            return True, f"{port} @ {baud}"
        except Exception as e:
            return False, str(e)

    def disconnect(self):
        if not self.sim and self.ph:
            try:
                for i in [3, 4]:
                    self.pkh.write1ByteTxRx(self.ph, i, ADDR_TORQUE_ENABLE, 0)
                self.ph.closePort()
            except Exception:
                pass
        self.connected = False

    def ping(self, mid):
        if self.sim:
            return True
        try:
            _, r, _ = self.pkh.ping(self.ph, mid)
            return r == COMM_SUCCESS
        except Exception:
            return False

    def init_motor(self, mid):
        """Initialise toujours en MODE_POSITION — valable pour les deux moteurs."""
        if self.sim:
            return
        try:
            self.pkh.write1ByteTxRx(self.ph, mid, ADDR_TORQUE_ENABLE, 0)
            time.sleep(0.03)
            self.pkh.write1ByteTxRx(self.ph, mid, ADDR_OPERATING_MODE, MODE_POSITION)
            time.sleep(0.03)
            self.pkh.write1ByteTxRx(self.ph, mid, ADDR_TORQUE_ENABLE, 1)
            self.pkh.write4ByteTxRx(self.ph, mid, ADDR_PROFILE_ACCEL, PROFILE_ACCEL)
            self.pkh.write4ByteTxRx(self.ph, mid, ADDR_PROFILE_VEL,   PROFILE_VEL)
        except Exception as e:
            print(f"Erreur init moteur {mid}: {e}")

    def set_position(self, mid, pos):
        pos = max(0, min(4095, int(pos)))
        if self.sim:
            self._pos[mid] = pos
            return
        try:
            self.pkh.write4ByteTxRx(self.ph, mid, ADDR_GOAL_POSITION, pos)
        except Exception as e:
            print(f"Erreur set_position {mid}: {e}")

    def get_position(self, mid):
        if self.sim:
            return self._pos[mid]
        try:
            v, r, _ = self.pkh.read4ByteTxRx(self.ph, mid, ADDR_PRESENT_POS)
            return v if r == COMM_SUCCESS else None
        except Exception:
            return None

    def get_temp(self, mid):
        if self.sim:
            return 38
        try:
            v, r, _ = self.pkh.read1ByteTxRx(self.ph, mid, ADDR_PRESENT_TEMP)
            return v if r == COMM_SUCCESS else None
        except Exception:
            return None

    def get_load(self, mid):
        if self.sim:
            return 150
        try:
            v, r, _ = self.pkh.read2ByteTxRx(self.ph, mid, ADDR_PRESENT_LOAD)
            return v if r == COMM_SUCCESS else None
        except Exception:
            return None


class ArduinoController:
    def __init__(self):
        self.serial    = None
        self.connected = False
        self._running  = False
        self._thread   = None
        self.callback  = None

    def connect(self, port, baud):
        try:
            self.serial = serial.Serial(port, baud, timeout=1)
            time.sleep(2)
            self.serial.flushInput()
            self.connected = True
            return True, f"{port} @ {baud}"
        except Exception as e:
            return False, str(e)

    def disconnect(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1)
        try:
            if self.serial:
                self.serial.close()
        except Exception:
            pass
        self.connected = False

    def start_reading(self, callback):
        self.callback = callback
        self._running = True
        self._thread  = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self):
        while self._running and self.connected:
            try:
                ligne = self.serial.readline().decode("utf-8", errors="ignore").strip()
                if not ligne:
                    continue
                parts = ligne.split(",")
                if len(parts) != 3:
                    continue
                btn1 = int(parts[0])
                btn2 = int(parts[1])
                pot  = int(parts[2])
                if self.callback:
                    self.callback(btn1, btn2, pot)
            except (ValueError, serial.SerialException):
                continue
            except Exception:
                break


# ══════════════════════════════════════════════════════════════════
# ÉTAT GLOBAL
# ══════════════════════════════════════════════════════════════════
class SystemState:
    def __init__(self):
        self.bus     = DynamixelBus()
        self.arduino = ArduinoController()
        self.connected_dxl  = False
        self.connected_ard  = False
        self.polling_active = False

        self.motors = {
            3: {
                "zero_position": None,
                "angle_min": -90.0,
                "angle_max":  90.0,
                "online":      False,
                "target_angle": 0.0,
                "has_arduino": False,
            },
            4: {
                "zero_position": None,
                "angle_min": -45.0,
                "angle_max":  45.0,
                "online":      False,
                "target_angle": 0.0,
                "has_arduino": True,
                # État boutons pour la logique de maintien
                "btn1_held": False,
                "btn2_held": False,
                "hold_thread": None,
                "hold_active": False,
            }
        }

state = SystemState()

# ══════════════════════════════════════════════════════════════════
# FLASK + SOCKETIO
# ══════════════════════════════════════════════════════════════════
app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')


@app.route('/')
def index():
    return render_template('index.html')


# ── CONNEXION ────────────────────────────────────────────────────
@socketio.on('connect_hardware')
def handle_connect(data):
    dxl_port = data.get('dxl_port', 'COM4')
    dxl_baud = int(data.get('dxl_baud', 57600))
    ard_port = data.get('ard_port', 'COM5')

    print(f"🔌 Connexion: DXL={dxl_port}@{dxl_baud}, ARD={ard_port}")

    ok_dxl, msg_dxl = state.bus.connect(dxl_port, dxl_baud)
    if not ok_dxl:
        emit('connection_status', {'status': 'error', 'msg': f"Erreur DXL: {msg_dxl}"})
        return

    state.connected_dxl = True

    ok_ard, msg_ard = state.arduino.connect(ard_port, 9600)
    state.connected_ard = ok_ard

    # Initialisation moteurs — TOUS en mode POSITION
    for mid in [3, 4]:
        online = state.bus.ping(mid)
        state.motors[mid]["online"] = online
        if online:
            state.bus.init_motor(mid)

    if ok_ard:
        state.arduino.start_reading(handle_arduino_data)

    if not state.polling_active:
        state.polling_active = True
        threading.Thread(target=polling_loop, daemon=True).start()

    emit('connection_status', {
        'status': 'success',
        'msg': f"DXL: {msg_dxl} | ARD: {msg_ard if ok_ard else 'Erreur'}",
        'motors': {
            3: {'online': state.motors[3]['online']},
            4: {'online': state.motors[4]['online']}
        }
    })


@socketio.on('disconnect_hardware')
def handle_disconnect():
    _stop_all_hold_threads()
    state.polling_active = False
    state.arduino.disconnect()
    state.bus.disconnect()
    state.connected_dxl = False
    state.connected_ard = False
    emit('connection_status', {'status': 'disconnected', 'msg': 'Déconnecté'})


# ── CALIBRATION ──────────────────────────────────────────────────
@socketio.on('zero_motor')
def handle_zero(data):
    mid = int(data['id'])
    pos = state.bus.get_position(mid)
    if pos is not None:
        state.motors[mid]['zero_position']  = pos
        state.motors[mid]['target_angle']   = 0.0
        emit('zero_confirmed', {'id': mid, 'position': pos})
    else:
        emit('error', {'msg': f"Impossible de lire la position du moteur {mid}"})


# ── LIMITES ───────────────────────────────────────────────────────
@socketio.on('update_limits')
def handle_limits(data):
    mid     = int(data['id'])
    new_min = float(data['min'])
    new_max = float(data['max'])
    if new_min >= new_max:
        emit('error', {'msg': "Min doit être < Max"})
        return
    state.motors[mid]['angle_min'] = new_min
    state.motors[mid]['angle_max'] = new_max
    # Restreindre l'angle cible si hors limites
    state.motors[mid]['target_angle'] = max(new_min, min(new_max,
                                            state.motors[mid]['target_angle']))
    emit('limits_updated', {'id': mid, 'min': new_min, 'max': new_max})


# ── COMMANDE ANGULAIRE (slider / bouton Appliquer) ────────────────
@socketio.on('apply_angle')
def handle_apply(data):
    mid   = int(data['id'])
    angle = float(data['angle'])

    # Respect des limites
    angle = max(state.motors[mid]['angle_min'],
                min(state.motors[mid]['angle_max'], angle))

    zero_pos = state.motors[mid]['zero_position']
    if zero_pos is None:
        emit('error', {'msg': f"Moteur {mid} non calibré"})
        return

    state.motors[mid]['target_angle'] = angle
    tick_offset  = int((angle / 360.0) * 4096)
    target_ticks = max(0, min(4095, zero_pos + tick_offset))
    state.bus.set_position(mid, target_ticks)


# ── RETOUR À ZÉRO GLOBAL ─────────────────────────────────────────
@socketio.on('global_zero')
def handle_global_zero():
    _stop_all_hold_threads()

    def _do():
        for mid in [3, 4]:
            m = state.motors[mid]
            if m['zero_position'] is not None and m['online']:
                state.bus.set_position(mid, m['zero_position'])
                m['target_angle'] = 0.0
                time.sleep(0.05)
        socketio.emit('global_zero_done')

    threading.Thread(target=_do, daemon=True).start()


# ══════════════════════════════════════════════════════════════════
# GESTION ARDUINO — MODE POSITION INCRÉMENTAL + LIMITES
# ══════════════════════════════════════════════════════════════════
def _stop_all_hold_threads():
    """Arrête toutes les boucles de maintien bouton."""
    for mid in [3, 4]:
        m = state.motors[mid]
        if m.get('has_arduino'):
            m['hold_active'] = False


def _arduino_hold_loop(mid, direction):
    """
    Tourne en arrière-plan tant que le bouton est maintenu.
    Envoie un pas de ARDUINO_STEP degrés toutes les ARDUINO_TICK_MS ms.
    S'arrête dès que hold_active passe à False ou que la limite est atteinte.
    """
    m = state.motors[mid]
    while m['hold_active']:
        zero_pos = m['zero_position']
        if zero_pos is None or not m['online']:
            break

        current = m['target_angle']
        new_angle = current + direction * ARDUINO_STEP
        new_angle = max(m['angle_min'], min(m['angle_max'], new_angle))

        if new_angle == current:
            # Limite atteinte
            break

        m['target_angle'] = new_angle
        tick_offset  = int((new_angle / 360.0) * 4096)
        target_ticks = max(0, min(4095, zero_pos + tick_offset))
        state.bus.set_position(mid, target_ticks)

        # Notifie le front-end pour mettre à jour le slider
        socketio.emit('arduino_position_update', {
            'id': mid,
            'angle': round(new_angle, 1)
        })

        time.sleep(ARDUINO_TICK_MS / 1000.0)

    # Fin de boucle : STOP
    m['hold_active'] = False
    socketio.emit('arduino_data', {
        'btn1': 0, 'btn2': 0,
        'pot': 0,
        'mode': 'STOP'
    })


def handle_arduino_data(btn1, btn2, pot):
    """Callback appelé depuis le thread Arduino."""
    mid = 4
    m   = state.motors[mid]

    btn1_held = bool(btn1)
    btn2_held = bool(btn2)

    prev_btn1 = m.get('btn1_held', False)
    prev_btn2 = m.get('btn2_held', False)

    m['btn1_held'] = btn1_held
    m['btn2_held'] = btn2_held

    # Détermine changement d'état
    btn1_rising  = btn1_held and not prev_btn1
    btn2_rising  = btn2_held and not prev_btn2
    btn1_falling = not btn1_held and prev_btn1
    btn2_falling = not btn2_held and prev_btn2

    # Arrêt si relâchement
    if btn1_falling or btn2_falling:
        m['hold_active'] = False

    # Démarrage si front montant
    if (btn1_rising and not btn2_held) or (btn2_rising and not btn1_held):
        m['hold_active'] = False  # Stoppe l'éventuel thread précédent
        time.sleep(0.01)          # Laisse le temps au thread de s'arrêter

        direction = +1 if btn1_held else -1
        mode_label = "▶ AVANT" if direction > 0 else "◀ ARRIÈRE"

        m['hold_active'] = True
        t = threading.Thread(
            target=_arduino_hold_loop,
            args=(mid, direction),
            daemon=True
        )
        t.start()
        m['hold_thread'] = t

        socketio.emit('arduino_data', {
            'btn1': btn1, 'btn2': btn2,
            'pot': pot, 'mode': mode_label
        })
    else:
        # Mise à jour debug (même si pas de changement)
        mode = "■ STOP"
        if btn1_held and not btn2_held:
            mode = "▶ AVANT"
        elif btn2_held and not btn1_held:
            mode = "◀ ARRIÈRE"
        socketio.emit('arduino_data', {
            'btn1': btn1, 'btn2': btn2,
            'pot': pot, 'mode': mode
        })


# ══════════════════════════════════════════════════════════════════
# POLLING TÉLÉMÉTRIE
# ══════════════════════════════════════════════════════════════════
def polling_loop():
    while state.polling_active:
        for mid in [3, 4]:
            if not state.motors[mid]['online']:
                continue
            try:
                pos  = state.bus.get_position(mid)
                temp = state.bus.get_temp(mid)
                load = state.bus.get_load(mid)

                angle = None
                zero  = state.motors[mid]['zero_position']
                if pos is not None and zero is not None:
                    angle = ((pos - zero) / 4096.0) * 360.0
                    angle = max(state.motors[mid]['angle_min'],
                                min(state.motors[mid]['angle_max'], angle))
                    angle = round(angle, 1)

                load_pct = direction = None
                if load is not None:
                    if load <= 1023:
                        load_pct  = round((load / 1023) * 100)
                        direction = "CW"
                    else:
                        load_pct  = round(((load - 1024) / 1023) * 100)
                        direction = "CCW"

                socketio.emit('telemetry', {
                    'id': mid, 'angle': angle,
                    'temp': temp,
                    'load_pct': load_pct, 'direction': direction
                })
            except Exception as e:
                print(f"Erreur polling {mid}: {e}")
        time.sleep(0.2)


# ══════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════
if __name__ == '__main__':
    print("=" * 60)
    print("🚀 ETO Web Controller")
    print(f"SDK: {'✅' if SDK_OK else '⚠️  SIMULATION'}")
    print("URL: http://localhost:5000")
    print("=" * 60)
    socketio.run(app, host='0.0.0.0', port=5000,
                 debug=False, allow_unsafe_werkzeug=True)
