// วาดหน้า Haro บนจอกลม GC9A01 แบบเดียวกับ Face ใน haro-laptop/haro.py (ย่อลงครึ่งหนึ่ง)
#pragma once

#include <LovyanGFX.hpp>
#include <math.h>
#include <string.h>

#include "config.h"

class Tft : public lgfx::LGFX_Device {
 public:
  Tft() {
    auto bus = bus_.config();
    bus.spi_host = SPI2_HOST;
    bus.spi_mode = 0;
    bus.freq_write = TFT_SPI_HZ;
    bus.dma_channel = SPI_DMA_CH_AUTO;
    bus.pin_sclk = PIN_TFT_SCK;
    bus.pin_mosi = PIN_TFT_MOSI;
    bus.pin_miso = -1;
    bus.pin_dc = PIN_TFT_DC;
    bus_.config(bus);
    panel_.setBus(&bus_);

    auto panel = panel_.config();
    panel.pin_cs = PIN_TFT_CS;
    panel.pin_rst = PIN_TFT_RST;
    panel.pin_busy = -1;
    panel.panel_width = SCREEN_SIZE;
    panel.panel_height = SCREEN_SIZE;
    panel.invert = true;
    panel.readable = false;
    panel_.config(panel);

    if (PIN_TFT_BL >= 0) {
      auto light = light_.config();
      light.pin_bl = PIN_TFT_BL;
      light.pwm_channel = 7;
      light_.config(light);
      panel_.setLight(&light_);
    }

    setPanel(&panel_);
  }

 private:
  lgfx::Panel_GC9A01 panel_;
  lgfx::Bus_SPI bus_;
  lgfx::Light_PWM light_;
};

enum Expr { EXPR_NORMAL, EXPR_HAPPY, EXPR_SLEEPY, EXPR_SLEEP, EXPR_SAD, EXPR_SURPRISED, EXPR_WINK };

// ชื่อตรงกับคำสั่ง E ของ haro-laptop คืน -1 ถ้าไม่รู้จัก
inline int parseExpr(const char* name) {
  static const char* const NAMES[] = {"normal", "happy", "sleepy", "sleep", "sad", "surprised", "wink"};
  for (int i = 0; i < 7; i++) {
    if (strcmp(name, NAMES[i]) == 0) return i;
  }
  return -1;
}

// ท่าทางของหน้าหนึ่งเฟรม ตรงกับ pose ที่ Brain ใน haro.py สร้าง (คำสั่ง F)
struct Pose {
  float x = 0, y = 0;     // ทิศที่มอง -1 ถึง 1
  float roll = 0;         // เอียงคอ องศา
  float blink = 0;        // 0 = ลืมตา, 1 = หลับตาสนิท
  float bounce = 0;       // เด้งขึ้นลง หน่วยพิกเซลของหน้าต่าง haro.py (ใหญ่กว่าจอ 2 เท่า)
  float mouth = 0;        // อ้าปาก 0 ถึง 1
  bool blush = false;
  bool zzz = false;
  Expr expr = EXPR_NORMAL;
};

class Face {
 public:
  bool begin() {
    tft_.init();
    tft_.setRotation(TFT_ROTATION);
    tft_.setBrightness(255);
    // RAM ภายในเร็วที่สุด ถ้าไม่พอ (กล้องใช้ไปแล้ว) ใช้ PSRAM ถ้ายังไม่ได้ใช้ 8 บิต (58KB) สีหยาบขึ้นเล็กน้อย
    canvas_.setColorDepth(16);
    canvas_.setPsram(false);
    if (canvas_.createSprite(SCREEN_SIZE, SCREEN_SIZE)) return true;
    canvas_.setPsram(true);
    if (canvas_.createSprite(SCREEN_SIZE, SCREEN_SIZE)) return true;
    canvas_.setPsram(false);
    canvas_.setColorDepth(8);
    return canvas_.createSprite(SCREEN_SIZE, SCREEN_SIZE) != nullptr;
  }

  // ท่าทางที่บอร์ดสร้างเองตอนยังไม่ได้ต่อ haro-laptop: กะพริบตาและหายใจ
  Pose idlePose(Expr expr, float panDeg, uint32_t nowMs) {
    Pose p;
    p.expr = expr;
    p.x = panDeg / PAN_LIMIT_DEG;
    float now = nowMs / 1000.0f;
    float period = expr == EXPR_SLEEP ? 5.0f : 3.5f;
    p.bounce = sinf(now * 2 * M_PI / period) * 3;
    p.zzz = expr == EXPR_SLEEP;
    p.blush = expr == EXPR_HAPPY;
    if (nowMs >= nextBlink_) {
      blinkStart_ = nowMs;
      nextBlink_ = nowMs + random(2500, 6000);
    }
    uint32_t age = nowMs - blinkStart_;
    bool canBlink = expr == EXPR_NORMAL || expr == EXPR_SURPRISED || expr == EXPR_SAD || expr == EXPR_SLEEPY;
    if (canBlink && age < 160) p.blink = 1 - fabsf(2 * age / 160.0f - 1);
    return p;
  }

  // แปลจาก Face.draw ของ haro.py ทุกขนาดหารสอง (หน้าต่าง 480 → จอ 240)
  void draw(const Pose& p, uint32_t nowMs) {
    canvas_.fillSprite(screen_);
    const float c = SCREEN_SIZE / 2.0f;
    // haro.py หมุนทั้งหัวตาม roll และเลื่อนตาม x จอนี้หมุนตำแหน่งของแต่ละส่วนแทน
    float a = p.roll * (float)M_PI / 180;
    ca_ = cosf(a);
    sa_ = sinf(a);
    float x = p.x * FACE_X_SIGN;
    shift_ = x * 7;

    float ex = c + x * 24;
    float ey = c - 7 + p.y * 17 + p.bounce / 2;
    Expr left = p.expr == EXPR_WINK ? EXPR_NORMAL : p.expr;
    Expr right = p.expr == EXPR_WINK ? EXPR_HAPPY : p.expr;
    drawEye(ex - 48, ey, left, p.blink, -1);
    drawEye(ex + 48, ey, right, p.blink, 1);

    if (p.blush) {
      for (int sx = -1; sx <= 1; sx += 2) {
        float bx, by;
        place(ex + sx * 59, ey + 40.5f, bx, by);
        canvas_.fillEllipse(bx, by, 14, 5, blush_);
      }
    }
    if (p.mouth > 0.05f) {
      float mx, my;
      place(ex, ey + 56, mx, my);
      float rx = (15 + 8 * p.mouth) / 2, ry = (4 + 22 * p.mouth) / 2;
      for (int t = 0; t < 3; t++) canvas_.drawEllipse(mx, my, rx - t, max(1.0f, ry - t), eye_);
    }
    if (p.zzz) drawZzz(nowMs / 1000.0f);
    canvas_.pushSprite(&tft_, 0, 0);
  }

 private:
  static constexpr float EYE_W = 46, EYE_H = 62;

  // จุดในกรอบของหัว → จุดบนจอ หลังหมุนตาม roll รอบกลางจอและเลื่อนตาม x
  void place(float x, float y, float& ox, float& oy) const {
    const float c = SCREEN_SIZE / 2.0f;
    float dx = x - c, dy = y - c;
    ox = c + dx * ca_ - dy * sa_ + shift_;
    oy = c + dx * sa_ + dy * ca_;
  }

  void drawEye(float hx, float hy, Expr kind, float blink, int side) {
    float cx, cy;
    place(hx, hy, cx, cy);
    if (kind == EXPR_HAPPY) {       // ตาปิดยิ้ม ^ ^
      drawArc(cx, cy + 8, EYE_W * 0.42f, EYE_H * 0.3f, 0, M_PI, 4);
      return;
    }
    if (kind == EXPR_SLEEP) {       // ตาปิดหลับ
      drawArc(cx, cy - 5, EYE_W * 0.42f, EYE_H * 0.2f, M_PI, 2 * M_PI, 3);
      return;
    }
    float s = kind == EXPR_SURPRISED ? 1.15f : 1.0f;
    float ew = EYE_W * s;
    float eh = max(5.0f, EYE_H * s * (1 - blink));
    float top = cy - eh / 2;
    float left = cx - ew / 2;
    canvas_.fillRoundRect(left, top, ew, eh, min(ew, eh) / 2, eye_);
    if (eh > 18 && kind != EXPR_SAD) {
      canvas_.fillCircle(cx - ew * 0.18f, cy - eh * 0.22f, ew * 0.13f, white_);
    }
    if (kind == EXPR_SLEEPY) {
      canvas_.fillRect(left - 2, top - 2, ew + 4, eh * 0.5f + 2, screen_);
    } else if (kind == EXPR_SAD) {
      float outer = cx + side * ew / 2;
      canvas_.fillTriangle(left - 2, top - 2, left + ew + 2, top - 2, outer + side * 2, top + eh * 0.45f, screen_);
      canvas_.fillCircle(cx - side * ew * 0.1f, cy + eh * 0.05f, ew * 0.11f, white_);
    }
  }

  // เส้นโค้งหนาแบบขอบมน (วาดเป็นวงกลมเล็กๆ ต่อกัน)
  void drawArc(float cx, float cy, float rx, float ry, float a0, float a1, int r) {
    const int steps = 24;
    for (int i = 0; i <= steps; i++) {
      float a = a0 + (a1 - a0) * i / steps;
      canvas_.fillCircle(cx + rx * cosf(a), cy - ry * sinf(a), r, eye_);
    }
  }

  // z ลอยขึ้นแล้วจางหาย (จอไม่มีความโปร่งใส จึงไล่สีเข้าหาสีพื้นแทน)
  void drawZzz(float now) {
    const float c = SCREEN_SIZE / 2.0f;
    canvas_.setTextSize(2);
    for (int i = 0; i < 3; i++) {
      float p = fmodf(now * 0.4f + i / 3.0f, 1.0f);
      uint8_t r = 143 + (24 - 143) * p, g = 227 + (34 - 227) * p, b = 234 + (36 - 234) * p;
      canvas_.setTextColor(lgfx::color565(r, g, b));
      float zx, zy;
      place(c + 45 + i * 9 + p * 10, c - 35 - p * 45, zx, zy);
      canvas_.setCursor(zx, zy);
      canvas_.print("z");
    }
  }

  const uint16_t screen_ = lgfx::color565(24, 34, 36);
  const uint16_t eye_ = lgfx::color565(143, 227, 234);
  const uint16_t white_ = lgfx::color565(240, 250, 250);
  const uint16_t blush_ = lgfx::color565(226, 120, 150);

  Tft tft_;
  LGFX_Sprite canvas_{&tft_};
  float ca_ = 1, sa_ = 0, shift_ = 0;
  uint32_t nextBlink_ = 3000;
  uint32_t blinkStart_ = 0;
};
