// ตั้งค่าทั้งหมดของ Haro bot (ปรับได้)
#pragma once

#include <Arduino.h>
#include "esp_camera.h"

// ============================================================
// ขา (ESP32-CAM AI-Thinker + ESP32-CAM-MB)
// IO14/13/15 เป็นขา HSPI ตัวจริงของชิป จอจึงวิ่ง 40 MHz ได้
// IO12 และ IO2 เป็นขา strapping: IO12 ห้ามถูกดึงเป็น HIGH ตอนเปิดเครื่อง (บอร์ดจะไม่บูต)
//   IO2 ต้อง LOW หรือลอยตอนแฟลช
// ห้ามเสียบ SD card เพราะช่อง SD ใช้ IO2, 4, 12, 13, 14, 15 ร่วมกัน
// ============================================================
constexpr int PIN_TFT_SCK = 14;
constexpr int PIN_TFT_MOSI = 13;
constexpr int PIN_TFT_CS = 15;
constexpr int PIN_TFT_DC = 2;
constexpr int PIN_TFT_RST = -1;           // -1 = ต่อ 3V3 ตรง ใช้ software reset แทน
constexpr int PIN_TFT_BL = -1;            // -1 = ปล่อยลอย จอสว่างเต็มตลอด

constexpr int PIN_SERVO_PAN = 12;

// ============================================================
// Serial (ช่อง USB ของบอร์ด MB) ต้องตรงกับ --baud ของ haro.py และ monitor_speed
// 460800 ได้ภาพราว 7 เฟรมต่อวินาที ทดสอบแล้วบน Mac 921600 ใช้ไม่ได้กับไดรเวอร์ CH340 ของ macOS
// ============================================================
constexpr uint32_t SERIAL_BAUD = 460800;

// ============================================================
// กล้อง OV2640 (ส่งภาพ JPEG ผ่าน serial เมื่อ haro.py สั่ง C 1)
// ============================================================
constexpr framesize_t CAM_FRAMESIZE = FRAMESIZE_QVGA;   // 320x240 พอสำหรับหาหน้า
constexpr int CAM_JPEG_QUALITY = 12;      // 10-63 ยิ่งมากยิ่งไฟล์เล็ก ภาพหยาบ
constexpr bool CAM_HMIRROR = false;       // ภาพกลับซ้ายขวา ให้สลับค่า
constexpr bool CAM_VFLIP = false;         // ภาพกลับหัว ให้สลับค่า
constexpr uint32_t CAM_IDLE_STOP_MS = 3000;   // ไม่ได้ยินคำสั่งจากคอมนานเท่านี้ หยุดส่งภาพเอง

// ============================================================
// Servo
// ============================================================
// 1 = MG996R 360 องศา (continuous) สั่งได้แค่ความเร็ว ใช้เวลากะมุมเอา
// 0 = MG996R 180 องศา (positional) สั่งมุมได้จริง
#define SERVO_CONTINUOUS 0

constexpr float PAN_LIMIT_DEG = 35;     // ต้องไม่แคบกว่าที่ haro-laptop ส่งมา
constexpr float ROLL_LIMIT_DEG = 20;    // ไม่มี servo เอียงคอ ใช้แค่เอียงตาบนจอ

struct ServoConfig {
  int pin;
  int channel;        // ช่อง LEDC (กล้องใช้ช่อง 0 timer 0 อยู่ ห้ามใช้ช่อง 0-1)
  int sign;           // หมุนกลับทิศ ให้เปลี่ยนเป็น -1
  int centerUs;       // ความกว้างพัลส์ที่หยุดนิ่ง (continuous) หรืออยู่ตรงกลาง (positional)
  int cruiseUs;       // continuous: บวก/ลบจาก center เท่านี้เพื่อหมุน
  float dpsPlus;      // continuous: ความเร็วจริง (องศา/วินาที) ตอนมุมเพิ่ม วัดจาก README
  float dpsMinus;     // continuous: ความเร็วจริงตอนมุมลด
};

constexpr ServoConfig PAN_SERVO = {PIN_SERVO_PAN, 2, -1, 1500, 120, 120, 120};

constexpr float STOP_TOLERANCE_DEG = 2;   // continuous: ใกล้เป้าเท่านี้ถือว่าถึงแล้ว
constexpr float POSITIONAL_DPS = 180;     // positional: ความเร็วสูงสุดของการหัน
constexpr float POSITIONAL_US_PER_DEG = 1000.0f / 90;

// ============================================================
// จอ
// ============================================================
constexpr int SCREEN_SIZE = 240;
constexpr int TFT_SPI_HZ = 40000000;
constexpr int TFT_ROTATION = 2;          // หมุนภาพทีละ 90 องศา (0-3) ภาพกลับหัวให้เปลี่ยน 0 <-> 2
constexpr float FACE_X_SIGN = -1;        // ตาบนจอมองซ้ายขวาสลับกับหน้าต่างบนคอม ให้เปลี่ยน 1 <-> -1
