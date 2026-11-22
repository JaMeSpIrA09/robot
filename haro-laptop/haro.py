"""
Haro (laptop prototype)

หุ่นสัตว์เลี้ยงตั้งโต๊ะเวอร์ชันทดลองบนโน้ตบุ๊ก
- ตา: กล้องของคอม หาหน้าคนด้วย OpenCV + โมเดล YuNet
- หู: ไมค์ของคอม (ถ้าติดตั้ง sounddevice)
- เสียง: ไฟล์ wav ที่สร้างจาก microduck/sounds (Apache 2.0)
- หน้า: วาดบนจอกลม ขนาดเท่ากับจอ GC9A01 ที่จะใช้จริง (ขยาย 2 เท่า)
- ตัวหุ่น: ถ้าใส่ --port COM3 จะส่งคำสั่งไป ESP32 ผ่านสาย USB (ดู README)

รัน:  python haro.py
ปุ่ม:  คลิกที่หน้า หรือ Space = ลูบหัว   V = เปลี่ยนเสียง   I = ข้อมูล   M = ใช้เมาส์แทนหน้า   Q = ออก
"""

import argparse
import csv
import json
import math
import os
import random
import threading
import time
from datetime import datetime

import cv2
import numpy as np
import pygame

# ============================================================
# ตั้งค่า (ปรับได้)
# ============================================================
BASE = os.path.dirname(os.path.abspath(__file__))
SOUND_DIR = os.path.join(BASE, "sounds")   # เสียงแต่ละแบบอยู่ในโฟลเดอร์ย่อย เช่น sounds/haro
VOICE = "haro"              # เสียงเริ่มต้น (ชื่อโฟลเดอร์ใน sounds/) กด V ตอนรันเพื่อลองเสียงอื่น
FACE_MODEL = os.path.join(BASE, "models", "face_detection_yunet.onnx")
DATA_DIR = os.path.join(BASE, "data")
MEMORY_FILE = os.path.join(DATA_DIR, "haro_memory.json")
LOG_FILE = os.path.join(DATA_DIR, "haro_log.csv")
VOICE_FILE = os.path.join(DATA_DIR, "voice.txt")   # จำเสียงที่เลือกล่าสุด

WINDOW = 480                # หน้าต่างกว้างและสูง (จอกลม 240x240 ขยาย 2 เท่า)
CAM_VIEW_W = 480            # ภาพจากกล้องที่โชว์ข้างหน้า Haro (กด C เปิด/ปิด)
FPS = 30

# เวลา (วินาที) ตั้งให้สั้นไว้สำหรับเดโม
LOST_FACE_GRACE = 1.5       # หน้าหายไปนานเท่านี้ ถือว่าเจ้าของเดินออกไปแล้ว
GREET_AFTER_ABSENCE = 10    # เจ้าของหายไปนานเท่านี้ กลับมาแล้วจะทักทาย
YAWN_AFTER = 40             # อยู่คนเดียวนานเท่านี้ เริ่มหาว
NAP_AFTER = 120             # อยู่คนเดียวนานเท่านี้ หลับ
CLINGY_AFTER = 30           # เจ้าของอยู่แต่ไม่สนใจนานเท่านี้ เริ่มอ้อน
SULK_AFTER = 12             # อ้อนแล้วยังไม่สนใจ งอน
TRICK_EVERY = (8, 15)       # ระหว่างเจ้าของอยู่ จะทำท่าน่ารักทุกๆ กี่วินาที (สุ่ม)
REWARD_WINDOW = 5           # ลูบหัวภายในกี่วินาทีหลังทำท่า ถือว่าเจ้าของชอบท่านั้น

PAN_RANGE_DEG = 35          # มุมหันคอสูงสุดของหุ่นจริง
BAUD = 460800               # ต้องตรงกับ SERIAL_BAUD ใน haro-bot/src/config.h
ESP32_CAM_HFOV_DEG = 55     # มุมรับภาพแนวนอนของกล้อง ESP32-CAM (OV2640 เลนส์มาตรฐาน)
ESP32_CAM_SIGN = 1          # ใช้ --esp32-cam แล้วหัวหันหนีหน้า ให้เปลี่ยนเป็น -1

# สี (ตรงกับหน้า Haro เดิม)
BG = (15, 21, 22)
RIM = (44, 55, 57)
SCREEN = (24, 34, 36)
EYE = (143, 227, 234)
WHITE = (240, 250, 250)
BLUSH = (226, 120, 150)
TEXT = (190, 205, 205)

TRICKS = ["wiggle", "tilt", "chirp", "bounce", "wink"]


def ease(x):
    """ช้าตอนเริ่ม ช้าตอนจบ (จาก idle_head.rs ของ microduck)"""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


# ============================================================
# ตา: กล้อง + หาหน้า
# ============================================================
class Vision:
    """ใช้กล้องคอม (index) หรือกล้องบนหัวหุ่น ESP32-CAM ที่ส่งภาพมาทาง BodyLink (body)"""

    def __init__(self, index=0, body=None):
        self.face = None
        self.view = None            # (ภาพ 320 กว้าง, กรอบหน้าหรือ None, เวลา) ไว้โชว์บนจอ
        self.fps = 0.0
        self._stop = False
        self.body = body
        self.cap = None
        self.detector = cv2.FaceDetectorYN.create(FACE_MODEL, "", (320, 240), 0.7, 0.3, 50)
        if body:
            body.want_camera = True
            self.ok = body.ser is not None
            loop = self._loop_esp32
        else:
            backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
            self.cap = cv2.VideoCapture(index, backend)
            self.ok = self.cap.isOpened()
            loop = self._loop_laptop
        if self.ok:
            threading.Thread(target=loop, daemon=True).start()
        else:
            print("[vision] camera not found, press M to use the mouse as a face")

    def _detect(self, frame):
        """คืน (cx, cy, ขนาด) ของหน้าที่ใหญ่ที่สุด cx, cy อยู่ในช่วง -1 ถึง 1 หรือ None"""
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (320, int(h * 320 / w))) if w != 320 else frame
        sh, sw = small.shape[:2]
        self.detector.setInputSize((sw, sh))
        _, faces = self.detector.detect(small)
        now = time.time()
        if self.view:
            dt = now - self.view[2]
            if dt > 0:
                self.fps += (1 / dt - self.fps) * 0.1
        if faces is None or not len(faces):
            self.view = (small, None, now)
            return None
        x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])[:4]
        self.view = (small, (int(x), int(y), int(fw), int(fh)), now)
        return (x + fw / 2) / sw * 2 - 1, (y + fh / 2) / sh * 2 - 1, fw / sw

    def _loop_laptop(self):
        while not self._stop:
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            f = self._detect(frame)
            if f:
                cx, cy, size = f
                # กลับซ้ายขวา: Haro หันหน้าเข้าหาผู้ใช้
                self.face = (float(-cx), float(cy), float(size), time.time())

    def _loop_esp32(self):
        last_frame = time.time()
        warned = False
        bytes_at_gap = 0
        while not self._stop:
            got = self.body.wait_frame(0.5)
            if not got:
                gap = time.time() - last_frame
                if gap > 3 and not warned:
                    warned = True
                    bytes_at_gap = self.body.rx_bytes
                    print(time.strftime("%H:%M:%S"), "[vision] no image from ESP32 for 3 s,",
                          "port open" if self.body.ser else "port lost")
                elif warned and gap > 6 and bytes_at_gap >= 0:
                    flowing = self.body.rx_bytes - bytes_at_gap
                    print(time.strftime("%H:%M:%S"), f"[vision] still no image; {flowing} bytes received in last 3 s",
                          "(board silent)" if flowing == 0 else "(data arriving but no valid frames)")
                    bytes_at_gap = -1
                continue
            if warned:
                print(time.strftime("%H:%M:%S"), f"[vision] image back after {time.time() - last_frame:.1f} s")
                warned = False
            last_frame = time.time()
            jpeg, pan_deg = got
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                continue
            f = self._detect(frame)
            if f:
                cx, cy, size = f
                # กล้องหันไปพร้อมหัว ตำแหน่งในภาพจึงต้องบวกมุมหัวตอนถ่าย ให้เป็นมุมจริงในห้อง
                world = pan_deg + ESP32_CAM_SIGN * -cx * ESP32_CAM_HFOV_DEG / 2
                x = max(-1.0, min(1.0, world / PAN_RANGE_DEG))
                self.face = (float(x), float(cy), float(size), time.time())

    def view_surface(self, width):
        """ภาพล่าสุดจากกล้อง กว้าง width พร้อมกรอบหน้าสีเขียว หรือ None ถ้ายังไม่มีภาพ"""
        v = self.view
        if not v:
            return None
        small, box, _ = v
        h, w = small.shape[:2]
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        surf = pygame.image.frombuffer(rgb.tobytes(), (w, h), "RGB")
        k = width / w
        surf = pygame.transform.smoothscale(surf, (width, int(h * k)))
        if box:
            x, y, bw, bh = box
            pygame.draw.rect(surf, (80, 230, 120), (x * k, y * k, bw * k, bh * k), 3)
        return surf

    def latest(self):
        f = self.face
        if f and time.time() - f[3] < 0.4:
            return f[:3]
        return None

    def close(self):
        self._stop = True
        if self.body:
            self.body.want_camera = False
        time.sleep(0.1)
        if self.cap:
            self.cap.release()


# ============================================================
# หู: ไมค์ (ไม่บังคับ)
# ============================================================
class Ears:
    def __init__(self, enabled):
        self.ok = False
        self.level = 0.0
        self.floor = 0.01
        self.score = 0.0
        self.triggered = False
        self.mute_until = 0.0
        self.cooldown_until = 0.0
        if not enabled:
            return
        try:
            import sounddevice as sd
            self.stream = sd.InputStream(channels=1, samplerate=16000,
                                         blocksize=800, callback=self._cb)
            self.stream.start()
            self.ok = True
        except Exception as e:
            print("[ears] microphone off:", e)

    def _cb(self, indata, frames, t, status):
        rms = float(np.sqrt(np.mean(np.square(indata))))
        self.level = rms
        if rms < self.floor:
            self.floor = 0.9 * self.floor + 0.1 * rms
        else:
            self.floor = 0.999 * self.floor + 0.001 * rms
        now = time.time()
        if now < self.mute_until:          # ไม่ฟังเสียงตัวเอง
            self.score = 0.0
            return
        loud = rms > max(0.025, self.floor * 4)
        block = frames / 16000
        self.score = self.score + block if loud else max(0.0, self.score - block * 0.5)
        if self.score > 0.3 and now > self.cooldown_until:
            self.triggered = True
            self.score = 0.0
            self.cooldown_until = now + 3

    def heard(self):
        if self.triggered:
            self.triggered = False
            return True
        return False


# ============================================================
# เสียง
# ============================================================
class Voice:
    """เสียงแต่ละแบบคือโฟลเดอร์ใน sounds/ ที่มีไฟล์ชื่อ <tag>_<อะไรก็ได้>.wav
    tag ที่ใช้: greet, inquire, chirp, coo, peck, alarm"""

    def __init__(self, root, name):
        self.root = root
        self.bank = {}
        self.busy_until = 0.0
        self.ok = False
        self.name = None
        self.names = sorted(d for d in os.listdir(root)
                            if os.path.isdir(os.path.join(root, d))
                            and any(f.endswith(".wav") for f in os.listdir(os.path.join(root, d))))
        if not self.names:
            print("[voice] no voices found in", root)
            return
        try:
            pygame.mixer.init()
            self.ok = True
        except Exception as e:
            print("[voice] sound off:", e)
            return
        self.load(name if name in self.names else ("haro" if "haro" in self.names else self.names[0]))

    def load(self, name):
        folder = os.path.join(self.root, name)
        bank = {}
        for f in sorted(os.listdir(folder)):
            if f.endswith(".wav"):
                bank.setdefault(f.split("_")[0], []).append(pygame.mixer.Sound(os.path.join(folder, f)))
        self.bank, self.name = bank, name

    def next_voice(self):
        """สลับไปเสียงถัดไป แล้วร้องทักให้ฟัง"""
        if not self.ok:
            return
        i = (self.names.index(self.name) + 1) % len(self.names)
        self.load(self.names[i])
        self.play("greet")
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(VOICE_FILE, "w", encoding="utf-8") as f:
                f.write(self.name)
        except OSError:
            pass

    def play(self, tag):
        if not self.ok or tag not in self.bank:
            return
        pygame.mixer.stop()                 # เสียงใหม่ตัดเสียงเก่า (เหมือน microduck)
        snd = random.choice(self.bank[tag])
        snd.play()
        self.busy_until = time.time() + snd.get_length()


# ============================================================
# ตัวหุ่นจริง (ESP32) ใช้เมื่อใส่ --port
# ============================================================
class BodyLink:
    """คุยกับ ESP32 ทาง serial: ส่งคำสั่งเป็นบรรทัด รับบรรทัดข้อความ (T, HARO) และภาพ
    ภาพมาเป็น "J <จำนวนไบต์> <มุม pan ตอนถ่าย>\n" ตามด้วยข้อมูล JPEG"""

    def __init__(self, port, baud=BAUD):
        self.ser = None
        self.last_h = ""
        self.last_e = ""
        self.next_send = 0.0
        self.next_refresh = 0.0
        self.want_camera = False
        self.rx_bytes = 0                 # นับไบต์ที่รับ ใช้ดูว่าสายยังมีข้อมูลไหลตอนภาพหาย
        self._touched = False
        self._frame = None
        self._cond = threading.Condition()
        if not port:
            return
        try:
            import serial
            ser = serial.Serial()
            ser.port, ser.baudrate, ser.timeout = port, baud, 0.1
            # ESP32-CAM-MB ต่อ RTS เข้า EN และ DTR เข้า IO0 ปล่อยไว้จะรีเซ็ตหรือค้างบอร์ดตอนเปิดพอร์ต
            ser.dtr = False
            ser.rts = False
            ser.open()
            self.ser = ser
            threading.Thread(target=self._reader, daemon=True).start()
            print("[body] connected", port, baud)
        except Exception as e:
            print("[body] not connected:", e)

    def _lost(self, e):
        if self.ser:
            print("[body] disconnected:", e)
        self.ser = None
        with self._cond:
            self._cond.notify_all()

    def _reader(self):
        buf = bytearray()
        need = None                       # กำลังรอข้อมูลภาพ: (จำนวนไบต์, มุม pan)
        while self.ser:
            try:
                chunk = self.ser.read(max(1, self.ser.in_waiting))
            except Exception as e:
                self._lost(e)
                return
            self.rx_bytes += len(chunk)
            buf += chunk
            while True:
                if need:
                    size, pan = need
                    if len(buf) < size:
                        break
                    jpeg = bytes(buf[:size])
                    del buf[:size]
                    need = None
                    if jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9":
                        with self._cond:
                            self._frame = (jpeg, pan)
                            self._cond.notify_all()
                    else:
                        # ไบต์หายระหว่างทาง ข้อมูลที่อ่านไปอาจมีหัวภาพถัดไปปนอยู่ ใส่คืนให้หาใหม่
                        buf[:0] = jpeg[2:]
                    continue
                nl = buf.find(b"\n")
                if nl < 0:
                    if len(buf) > 256:            # ขยะยาวไม่มีขึ้นบรรทัดใหม่ เช่น log ตอนบูต
                        del buf[:-32]
                    break
                line = bytes(buf[:nl]).strip()
                del buf[:nl + 1]
                # หัวภาพอาจต่อท้ายข้อมูลภาพที่เสียโดยไม่มีขึ้นบรรทัดใหม่คั่น จึงหา "J " ตัวสุดท้ายในบรรทัด
                j = line.rfind(b"J ")
                if j >= 0:
                    try:
                        _, size, pan = line[j:].split()
                        size, pan = int(size), float(pan)
                        if 0 < size < 200000:
                            need = (size, pan)
                    except ValueError:
                        pass
                elif line == b"T":
                    self._touched = True
                elif line.startswith(b"haro:") or line == b"HARO READY":
                    # ข้อความจากบอร์ด เช่น สาเหตุที่รีเซ็ต ใช้หาว่าทำไมภาพหาย
                    msg = line.decode(errors="replace")
                    print(time.strftime("%H:%M:%S"), "[board]", msg)

    def wait_frame(self, timeout):
        """รอภาพใหม่จากกล้อง ESP32 คืน (jpeg, มุม pan) หรือ None"""
        with self._cond:
            if self._frame is None:
                self._cond.wait(timeout)
            f, self._frame = self._frame, None
        return f

    def send(self, pan_deg, roll_deg, expr, pose=None):
        if not self.ser:
            return
        now = time.time()
        if now < self.next_send:
            return
        self.next_send = now + 1 / 30          # จอบนหุ่นวาดตาม F ทุกเฟรม ส่งถี่เท่า FPS
        if now > self.next_refresh:          # ส่งซ้ำทุก 1 วินาที เผื่อบอร์ดรีเซ็ตตอนเปิดพอร์ต
            self.next_refresh = now + 1.0
            self.last_h = self.last_e = ""
            try:
                self.ser.write(b"C 1\n" if self.want_camera else b"C 0\n")
            except Exception as e:
                self._lost(e)
                return
        h = f"H {pan_deg:.0f} {roll_deg:.0f}\n"
        try:
            if h != self.last_h:
                self.ser.write(h.encode())
                self.last_h = h
            if expr != self.last_e:
                self.ser.write(f"E {expr}\n".encode())
                self.last_e = expr
            if pose:
                # ท่าทางหน้าทั้งเฟรม ให้จอบนหุ่นวาดหน้าเหมือนหน้าต่างนี้
                self.ser.write((
                    f"F {pose['x']:.3f} {pose['y']:.3f} {pose['roll']:.1f} {pose['blink']:.2f} "
                    f"{pose['bounce']:.1f} {pose['mouth']:.2f} {int(bool(pose['blush']))} "
                    f"{int(bool(pose['zzz']))} {pose['expr']}\n").encode())
        except Exception as e:
            self._lost(e)

    def touched(self):
        t, self._touched = self._touched, False
        return t

    def close(self):
        ser, self.ser = self.ser, None     # ให้ reader thread หยุดเงียบๆ ไม่พิมพ์ว่าหลุด
        if ser:
            try:
                ser.write(b"C 0\n")
                ser.close()
            except Exception:
                pass


# ============================================================
# ความจำ + เรียนรู้ว่าเจ้าของชอบอะไร
# ============================================================
class Memory:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.data = {
            "meets": 0,
            "pets": 0,
            "hours": [0] * 24,      # นาทีที่เจ้าของอยู่ แยกตามชั่วโมงของวัน
            "tricks": {t: {"tries": 0, "liked": 0} for t in TRICKS},
        }
        if os.path.exists(MEMORY_FILE):
            with open(MEMORY_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            self.data.update(saved)
            for t in TRICKS:
                self.data["tricks"].setdefault(t, {"tries": 0, "liked": 0})
        self._last_minute = None
        new_log = not os.path.exists(LOG_FILE)
        self._log = open(LOG_FILE, "a", newline="", encoding="utf-8")
        self._csv = csv.writer(self._log)
        if new_log:
            self._csv.writerow(["time", "event", "detail"])

    def log(self, event, detail=""):
        self._csv.writerow([datetime.now().isoformat(timespec="seconds"), event, detail])
        self._log.flush()

    def save(self):
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def count_presence(self, now):
        minute = int(now // 60)
        if minute != self._last_minute:
            self._last_minute = minute
            self.data["hours"][datetime.now().hour] += 1

    def usual_hour(self):
        """ตอนนี้เป็นช่วงที่เจ้าของมักอยู่ไหม"""
        hours = self.data["hours"]
        h = hours[datetime.now().hour]
        return h >= 5 and h >= 0.5 * max(hours)

    def score(self, trick):
        s = self.data["tricks"][trick]
        return (s["liked"] + 1) / (s["tries"] + 2)

    def choose_trick(self):
        """epsilon-greedy: ส่วนใหญ่เลือกท่าที่เจ้าของชอบ บางครั้งลองท่าอื่น"""
        untried = [t for t in TRICKS if self.data["tricks"][t]["tries"] < 2]
        if untried:
            return random.choice(untried)
        if random.random() < 0.2:
            return random.choice(TRICKS)
        return self.favorite()

    def favorite(self):
        return max(TRICKS, key=self.score)

    def tried(self, trick):
        self.data["tricks"][trick]["tries"] += 1

    def liked(self, trick):
        self.data["tricks"][trick]["liked"] += 1

    def close(self):
        self.save()
        self._log.close()


# ============================================================
# ท่าทางตอนว่าง (ดัดแปลงจาก microduck/robotd/src/idle_head.rs)
# ============================================================
class IdleLook:
    def __init__(self, now):
        self.pos = (0.0, 0.0, 0.0)          # x, y, roll
        self.start = self.pos
        self.target = self.pos
        self.move_t0 = now
        self.move_dur = 0.4
        self.hold_until = now + 1.0

    def update(self, now, idle_time):
        energy = max(0.3, math.exp(-idle_time / 60))     # ยิ่งว่างนาน ยิ่งช้าลง
        if now >= self.hold_until:
            self.start = self.pos
            if random.random() < 0.25:
                target = (0.0, 0.0, 0.0)                    # กลับมามองตรง
            else:
                for _ in range(5):
                    x = random.choice([-1, 1]) * random.uniform(0.3, 1.0) * energy
                    if abs(x - self.pos[0]) > 0.2:
                        break
                y = random.uniform(-0.3, 0.3) * energy
                roll = random.choice([-1, 1]) * random.uniform(8, 15) if random.random() < 0.25 else 0.0
                target = (x, y, roll)
            dist = abs(target[0] - self.pos[0]) + abs(target[1] - self.pos[1])
            self.target = target
            self.move_t0 = now
            self.move_dur = (0.25 + 0.35 * dist) / energy
            self.hold_until = now + self.move_dur + random.uniform(1.0, 3.0) / energy
        p = ease((now - self.move_t0) / self.move_dur)
        base = tuple(lerp(a, b, p) for a, b in zip(self.start, self.target))
        self.pos = base
        # ตาขยับนิดๆ ระหว่างค้างมอง ไม่หยุดนิ่งสนิท
        jitter = 0.04 * energy
        return (base[0] + jitter * math.sin(now * 1.7), base[1] + jitter * math.sin(now * 1.3), base[2])


# ============================================================
# สมอง: state machine
# ============================================================
class Brain:
    def __init__(self, voice, memory, now):
        self.voice = voice
        self.mem = memory
        self.state = "idle"
        self.t_state = now
        self.prev_state = "idle"
        self.present = False
        self.face = (0.0, 0.0, 0.2)
        self.last_face = 0.0
        self.left_at = now - 999            # เปิดเครื่องครั้งแรก เจอแล้วทักทาย
        self.alone_since = now
        self.last_attention = now
        self.next_trick = now + random.uniform(*TRICK_EVERY)
        self.next_yawn = now + YAWN_AFTER
        self.trick = None
        self.last_trick = None
        self.last_trick_t = -999.0
        self.trick_rewarded = True
        self.side = 1
        self.flags = set()
        self.idle = IdleLook(now)
        self.next_blink = now + random.uniform(2, 5)
        self.blink_t = -1.0
        # ท่าทางที่ส่งไปวาด
        self.look = [0.0, 0.0]
        self.roll = 0.0
        self.pose = {}

    # ---------- เปลี่ยน state ----------
    def go(self, state, now, detail=""):
        self.prev_state = self.state
        self.state = state
        self.t_state = now
        self.flags = set()
        self.mem.log(state, detail)

    def start_trick(self, name, now):
        self.trick = name
        self.last_trick = name
        self.last_trick_t = now
        self.trick_rewarded = False
        self.mem.tried(name)
        if name == "chirp":
            self.voice.play("chirp")

    def on_pet(self, now):
        if self.state == "petted" and now - self.t_state < 0.6:
            return
        self.last_attention = now
        self.mem.data["pets"] += 1
        if (self.last_trick and not self.trick_rewarded
                and now - self.last_trick_t <= REWARD_WINDOW):
            self.mem.liked(self.last_trick)
            self.trick_rewarded = True
            self.mem.log("trick_liked", self.last_trick)
        self.mem.save()
        self.voice.play(random.choice(["coo", "chirp"]))
        self.go("petted", now)

    # ---------- อัปเดตทุกเฟรม ----------
    def update(self, now, dt, face, heard, petted):
        arrived = False
        absent_for = 0.0
        if face:
            self.face = face
            self.last_face = now
            if not self.present:
                self.present = True
                arrived = True
                absent_for = now - self.left_at
                self.mem.log("owner_arrive", "first" if absent_for > 900 else f"away {absent_for:.0f}s")
        elif self.present and now - self.last_face > LOST_FACE_GRACE:
            self.present = False
            self.left_at = now
            self.alone_since = now
            self.mem.log("owner_leave")
        if self.present:
            self.mem.count_presence(now)

        # เหตุการณ์ที่ขัดจังหวะได้ทุก state
        if petted:
            self.on_pet(now)
        elif heard and self.state not in ("curious", "petted", "greet", "startle"):
            if self.state == "sleep":
                self.voice.play("alarm")
                self.go("startle", now, "heard")
            else:
                self.voice.play("inquire")
                self.side = random.choice([-1, 1])
                self.go("curious", now)
        elif arrived and self.state in ("idle", "sleep", "yawn"):
            if absent_for >= GREET_AFTER_ABSENCE:
                self.mem.data["meets"] += 1
                self.mem.save()
                self.voice.play("greet")
                self.go("greet", now, f"meet #{self.mem.data['meets']}")
            else:
                self.go("attend", now)

        target, roll, expr, bounce, mouth, extra = self._state_logic(now)

        # ค่อยๆ หันไปหาเป้าหมาย
        k = min(1.0, dt * (4 if self.state in ("sleep", "yawn") else 9))
        self.look[0] += (target[0] - self.look[0]) * k
        self.look[1] += (target[1] - self.look[1]) * k
        self.roll += (roll - self.roll) * min(1.0, dt * 10)

        # กะพริบตา
        blink = 0.0
        if now >= self.next_blink:
            self.blink_t = now
            self.next_blink = now + random.uniform(2.5, 6)
        if 0 <= now - self.blink_t < 0.16 and expr in ("normal", "surprised", "sad", "sleepy"):
            x = (now - self.blink_t) / 0.16
            blink = 1 - abs(2 * x - 1)

        breath = math.sin(now * 2 * math.pi / (5 if self.state == "sleep" else 3.5))
        self.pose = {
            "x": self.look[0], "y": self.look[1], "roll": self.roll,
            "expr": expr, "blink": blink, "bounce": bounce + breath * 3,
            "mouth": mouth, "zzz": "zzz" in extra, "blush": "blush" in extra,
        }
        return self.pose

    def _trick_motion(self, name, t):
        roll, bounce, expr = 0.0, 0.0, "normal"
        if name == "wiggle":
            roll = 10 * math.sin(t * 14) * max(0.0, 1 - t / 1.6)
            expr = "happy"
        elif name == "tilt":
            roll = 20 * self.side * (ease(t / 0.3) if t < 1.2 else ease((1.6 - t) / 0.4))
        elif name == "chirp":
            expr = "happy"
            bounce = -6 * abs(math.sin(t * 8))
        elif name == "bounce":
            bounce = -18 * abs(math.sin(t * 9))
        elif name == "wink":
            expr = "wink" if t < 0.9 else "normal"
        return roll, bounce, expr

    def _state_logic(self, now):
        s = self.state
        t = now - self.t_state
        face_xy = (self.face[0], self.face[1] * 0.6)
        target, roll, expr, bounce, mouth, extra = (0.0, 0.0), 0.0, "normal", 0.0, 0.0, set()

        if s == "idle":
            if self.present:
                self.go("attend", now)
                return self._state_logic(now)
            alone = now - self.alone_since
            x, y, roll = self.idle.update(now, alone)
            target = (x, y)
            expr = "sleepy" if alone > YAWN_AFTER else "normal"
            nap_after = NAP_AFTER * (2 if self.mem.usual_hour() else 1)   # ช่วงที่เจ้าของมักอยู่ จะรอนานขึ้น
            if alone > nap_after:
                self.go("sleep", now)
            elif alone > YAWN_AFTER and now > self.next_yawn:
                self.next_yawn = now + random.uniform(20, 40)
                self.go("yawn", now)

        elif s == "yawn":
            p = t / 2.6
            mouth = math.sin(math.pi * min(1.0, p))
            target, expr = (self.look[0] * 0.5, -0.35 * mouth), "sleepy"
            if p >= 1:
                self.go("idle", now)

        elif s == "sleep":
            target, expr, extra = (0.0, 0.25), "sleep", {"zzz"}

        elif s == "greet":
            excite = min(1.0, self.mem.data["meets"] / 10)
            target, expr, extra = face_xy, "happy", {"blush"}
            bounce = -(8 + 12 * excite) * abs(math.sin(t * 9)) * max(0.0, 1 - t / 2.5)
            if excite > 0.5 and t > 1.2 and "chirp" not in self.flags:
                self.flags.add("chirp")
                self.voice.play("chirp")
            if t > 2.5:
                self.last_attention = now
                self.go("attend", now)

        elif s == "attend":
            target = face_xy
            if not self.present:
                self.go("idle", now)
            elif now - self.last_attention > CLINGY_AFTER:
                self.go("clingy", now)
            elif now >= self.next_trick:
                self.side = 1 if self.face[0] >= 0 else -1
                self.start_trick(self.mem.choose_trick(), now)
                self.go("trick", now, self.trick)

        elif s == "trick":
            target = face_xy
            roll, bounce, expr = self._trick_motion(self.trick, t)
            if t > 1.6:
                self.next_trick = now + random.uniform(*TRICK_EVERY)
                self.go("attend" if self.present else "idle", now)

        elif s == "curious":
            target = face_xy if self.present else (0.0, 0.0)
            amount = ease(t / 0.3) if t < 1.2 else ease((1.6 - t) / 0.4)
            roll = 18 * self.side * amount
            expr = "surprised" if t < 0.4 else "normal"
            if t > 1.6:
                self.go("attend" if self.present else "idle", now)

        elif s == "startle":
            target, expr = (0.0, -0.2), "surprised"
            bounce = -14 * math.sin(math.pi * min(1.0, t / 0.4))
            if t > 1.2:
                self.alone_since = now
                self.go("attend" if self.present else "idle", now)

        elif s == "clingy":
            # อ้อนด้วยท่าที่เจ้าของคนนี้ชอบที่สุด
            if "start" not in self.flags:
                self.flags.add("start")
                self.voice.play("coo")
                self.side = 1 if self.face[0] >= 0 else -1
                self.start_trick(self.mem.favorite(), now)
            target = face_xy
            if t < 1.6:
                roll, bounce, expr = self._trick_motion(self.trick, t)
            if t > SULK_AFTER / 2 and "coo2" not in self.flags:
                self.flags.add("coo2")
                self.voice.play("coo")
            if not self.present:
                self.go("idle", now)
            elif t > SULK_AFTER:
                self.voice.play("peck")
                self.go("sulk", now)

        elif s == "sulk":
            away = (-0.95 if self.face[0] >= 0 else 0.95, 0.1)
            if t < 3.0 or 3.8 <= t:
                target, expr = away, "sad"
            else:                                   # แอบหันกลับมามอง
                target, expr = face_xy, "sleepy"
            if t > 5.5:
                self.last_attention = now - CLINGY_AFTER * 0.5
                self.go("attend" if self.present else "idle", now)

        elif s == "petted":
            target = face_xy if self.present else (0.0, 0.0)
            roll = 8 * math.sin(t * 12) * max(0.0, 1 - t / 2.2)
            expr, extra = "happy", {"blush"}
            if t > 2.2:
                self.alone_since = now
                self.go("attend" if self.present else "idle", now)

        return target, roll, expr, bounce, mouth, extra


# ============================================================
# วาดหน้า
# ============================================================
class Face:
    def __init__(self):
        self.small = pygame.font.SysFont(None, 22)
        self.zfont = pygame.font.SysFont(None, 44)

    def _eye(self, surf, cx, cy, kind, blink, side):
        w, h = 92, 124
        if kind in ("normal", "sleepy", "sad", "surprised"):
            s = 1.15 if kind == "surprised" else 1.0
            ew, eh = w * s, max(10.0, h * s * (1 - blink))
            rect = pygame.Rect(0, 0, ew, eh)
            rect.center = (cx, cy)
            pygame.draw.rect(surf, EYE, rect, border_radius=int(min(ew, eh) / 2))
            if eh > 36 and kind != "sad":
                pygame.draw.circle(surf, WHITE, (int(cx - ew * 0.18), int(cy - eh * 0.22)), int(ew * 0.13))
            top = cy - eh / 2
            if kind == "sleepy":
                pygame.draw.rect(surf, SCREEN, (cx - ew / 2 - 3, top - 3, ew + 6, eh * 0.5 + 3))
            elif kind == "sad":
                outer = cx + side * ew / 2
                pygame.draw.polygon(surf, SCREEN, [
                    (cx - ew / 2 - 4, top - 4), (cx + ew / 2 + 4, top - 4),
                    (outer + side * 4, top + eh * 0.45)])
                pygame.draw.circle(surf, WHITE, (int(cx - side * ew * 0.1), int(cy + eh * 0.05)), int(ew * 0.11))
        elif kind == "happy":                       # ตาปิดยิ้ม ^ ^
            self._arc(surf, cx, cy + 16, w * 0.42, h * 0.3, 0, math.pi, 9)
        elif kind == "sleep":                       # ตาปิดหลับ
            self._arc(surf, cx, cy - 10, w * 0.42, h * 0.2, math.pi, 2 * math.pi, 6)

    def _arc(self, surf, cx, cy, rx, ry, a0, a1, r):
        """เส้นโค้งหนาแบบขอบมน (วาดเป็นวงกลมเล็กๆ ต่อกัน)"""
        steps = 40
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pygame.draw.circle(surf, EYE, (int(cx + rx * math.cos(a)), int(cy - ry * math.sin(a))), r)

    def draw(self, screen, pose, now):
        screen.fill(BG)
        head = pygame.Surface((WINDOW, WINDOW), pygame.SRCALPHA)
        c = WINDOW // 2
        pygame.draw.circle(head, RIM, (c, c), c - 4)
        pygame.draw.circle(head, SCREEN, (c, c), c - 14)

        x, y = pose["x"], pose["y"]
        by = pose["bounce"]
        ex = c + x * 48
        ey = c - 14 + y * 34 + by
        expr = pose["expr"]
        left = "normal" if expr == "wink" else expr
        right = "happy" if expr == "wink" else expr
        self._eye(head, ex - 96, ey, left, pose["blink"], -1)
        self._eye(head, ex + 96, ey, right, pose["blink"], 1)

        if pose["blush"]:
            for sx in (-1, 1):
                pygame.draw.ellipse(head, BLUSH, (ex + sx * 118 - 28, ey + 70, 56, 22))
        if pose["mouth"] > 0.05:
            m = pose["mouth"]
            rect = pygame.Rect(0, 0, 30 + 16 * m, 8 + 44 * m)
            rect.center = (ex, ey + 112)
            pygame.draw.ellipse(head, EYE, rect, 6)
        if pose["zzz"]:
            for i in range(3):
                p = (now * 0.4 + i / 3) % 1
                img = self.zfont.render("z", True, EYE)
                img.set_alpha(int(255 * (1 - p)))
                head.blit(img, (c + 90 + i * 18 + p * 20, c - 70 - p * 90))

        rotated = pygame.transform.rotozoom(head, -pose["roll"], 1.0)
        rect = rotated.get_rect(center=(c + x * 14, c))
        screen.blit(rotated, rect)

    def overlay(self, screen, lines):
        for i, line in enumerate(lines):
            screen.blit(self.small.render(line, True, TEXT), (10, 10 + i * 18))


# ============================================================
# โปรแกรมหลัก
# ============================================================
def run(args, max_seconds=None):
    pygame.init()
    screen = pygame.display.set_mode((WINDOW, WINDOW))   # ขยายเมื่อมีกล้อง ดูด้านล่าง
    pygame.display.set_caption("Haro")
    clock = pygame.time.Clock()

    voice_name = getattr(args, "voice", None)
    if not voice_name:
        try:
            with open(VOICE_FILE, encoding="utf-8") as f:
                voice_name = f.read().strip()
        except OSError:
            voice_name = VOICE
    voice = Voice(SOUND_DIR, voice_name)
    pygame.display.set_caption(f"Haro  (voice: {voice.name})")
    mem = Memory()
    body = BodyLink(args.port, args.baud)
    if args.no_camera:
        vision = None
    elif args.esp32_cam:
        vision = Vision(body=body)
    else:
        vision = Vision(args.camera)
    ears = Ears(not args.no_mic)
    face_view = Face()
    start = time.time()
    brain = Brain(voice, mem, start)
    mem.log("start")

    mouse_face = vision is None or not vision.ok
    show_info = False
    show_cam = vision is not None and vision.ok
    small_font = pygame.font.SysFont(None, 22)

    def resize():
        return pygame.display.set_mode((WINDOW + (CAM_VIEW_W if show_cam else 0), WINDOW))

    screen = resize()
    running = True
    print("Haro is running. Click the face or press Space to pet. "
          "V = change voice, I = info, M = mouse as face, C = camera view, Q = quit")

    while running:
        dt = clock.tick(FPS) / 1000
        now = time.time()
        petted = False
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_q, pygame.K_ESCAPE):
                    running = False
                elif e.key == pygame.K_SPACE:
                    petted = True
                elif e.key == pygame.K_i:
                    show_info = not show_info
                elif e.key == pygame.K_m:
                    mouse_face = not mouse_face
                elif e.key == pygame.K_c and vision is not None and vision.ok:
                    show_cam = not show_cam
                    screen = resize()
                elif e.key == pygame.K_v:
                    voice.next_voice()
                    pygame.display.set_caption(f"Haro  (voice: {voice.name})")
                    print("voice:", voice.name)
            elif e.type == pygame.MOUSEBUTTONDOWN:
                mx, my = e.pos
                if math.hypot(mx - WINDOW / 2, my - WINDOW / 2) < WINDOW / 2:
                    petted = True

        if mouse_face:
            face = None
            if pygame.mouse.get_focused():
                mx, my = pygame.mouse.get_pos()
                face = (mx / WINDOW * 2 - 1, my / WINDOW * 2 - 1, 0.3)
        else:
            face = vision.latest()

        if body.touched():
            petted = True
        pose = brain.update(now, dt, face, ears.heard(), petted)
        ears.mute_until = voice.busy_until + 0.5

        face_view.draw(screen, pose, now)
        if show_cam:
            cam_rect = pygame.Rect(WINDOW, 0, CAM_VIEW_W, WINDOW)
            screen.fill((0, 0, 0), cam_rect)
            surf = vision.view_surface(CAM_VIEW_W)
            if surf:
                screen.blit(surf, surf.get_rect(center=cam_rect.center))
            label = f"{'ESP32-CAM' if args.esp32_cam else 'laptop camera'}  {vision.fps:.0f} fps"
            if not surf or now - vision.view[2] > 1.0:
                label += "  (no image)"
            screen.blit(small_font.render(label, True, TEXT), (WINDOW + 10, 10))
        if show_info:
            tricks = "  ".join(f"{t}:{mem.score(t):.2f}" for t in TRICKS)
            face_view.overlay(screen, [
                f"state: {brain.state}   owner: {'yes' if brain.present else 'no'}",
                f"camera: {'mouse' if mouse_face else (('esp32' if args.esp32_cam else 'laptop') if vision and vision.ok else 'off')}"
                f"   mic: {'on %.3f' % ears.level if ears.ok else 'off'}",
                f"meets: {mem.data['meets']}   pets: {mem.data['pets']}   voice: {voice.name}",
                f"favorite: {mem.favorite()}",
                tricks,
            ])
        pygame.display.flip()
        body.send(pose["x"] * PAN_RANGE_DEG, pose["roll"], pose["expr"], pose)

        if max_seconds and now - start > max_seconds:
            running = False

    mem.log("stop")
    print(f"Meets: {mem.data['meets']}  Pets: {mem.data['pets']}  Favorite trick: {mem.favorite()}")
    mem.close()
    if vision:
        vision.close()
    body.close()
    pygame.quit()


def main():
    p = argparse.ArgumentParser(description="Haro laptop prototype")
    p.add_argument("--camera", type=int, default=0, help="camera index (default 0)")
    p.add_argument("--port", default=None, help="ESP32 serial port, e.g. COM3")
    p.add_argument("--baud", type=int, default=BAUD, help=f"serial baud (default {BAUD})")
    p.add_argument("--esp32-cam", action="store_true",
                   help="use the ESP32-CAM camera on the robot's head (needs --port)")
    p.add_argument("--no-mic", action="store_true", help="turn the microphone off")
    p.add_argument("--no-camera", action="store_true", help="use the mouse as the face")
    p.add_argument("--voice", default=None, help="voice folder in sounds/, e.g. chick")
    args = p.parse_args()
    if args.esp32_cam and not args.port:
        p.error("--esp32-cam needs --port")
    run(args)


if __name__ == "__main__":
    main()
