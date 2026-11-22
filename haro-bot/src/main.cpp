// Haro bot (ESP32-CAM + ESP32-CAM-MB): รับคำสั่งจาก haro-laptop ผ่าน USB serial
//   H <pan> <roll>   มุมหัวเป็นองศา (มี servo แค่ pan ส่วน roll ใช้เอียงตาบนจอ)
//   E <expr>         หน้าตา (ใช้ตอนไม่มี F)
//   F <x> <y> <roll> <blink> <bounce> <mouth> <blush> <zzz> <expr>
//                    ท่าทางหน้าทั้งเฟรมจาก haro.py จอจะวาดเหมือนหน้าต่าง Haro บนคอม
//   C 1 / C 0        เปิด/ปิดการส่งภาพจากกล้อง
//   Z                ตั้งตำแหน่งหัวตอนนี้เป็นศูนย์
//   ?                บอร์ดตอบ HARO
// ภาพส่งกลับเป็น "J <จำนวนไบต์> <มุม pan ตอนถ่าย>\n" ตามด้วยข้อมูล JPEG

#include <Arduino.h>
#include <esp_system.h>

#include "camera.h"
#include "config.h"
#include "face.h"
#include "head.h"

constexpr int SERIAL_LINE_MAX = 96;
constexpr uint32_t POSE_TIMEOUT_MS = 1500;   // ไม่ได้ F นานเท่านี้ บอร์ดขยับหน้าเอง
constexpr int CONTROL_PERIOD_MS = 5;
constexpr int FRAME_PERIOD_MS = 33;

static Joint pan(PAN_SERVO);
static Face face;
static volatile int currentExpr = EXPR_NORMAL;
static volatile float currentPan = 0;
static Pose remotePose;
static volatile uint32_t lastPoseMs = 0;
static portMUX_TYPE poseLock = portMUX_INITIALIZER_UNLOCKED;

static bool faceReady = false;
static bool cameraReady = false;
static volatile bool streaming = false;
static volatile bool replyHaro = false;
static volatile uint32_t lastRxMs = 0;

static char lineBuf[SERIAL_LINE_MAX];
static int lineLen = 0;

static void handleLine(char* line) {
  lastRxMs = millis();
  float a, b;
  int on;
  char name[16];
  Pose p;
  int blush, zzz;
  if (line[0] == 'F' &&
      sscanf(line, "F %f %f %f %f %f %f %d %d %15s", &p.x, &p.y, &p.roll, &p.blink, &p.bounce, &p.mouth,
             &blush, &zzz, name) == 9) {
    int expr = parseExpr(name);
    p.expr = expr >= 0 ? (Expr)expr : EXPR_NORMAL;
    p.blush = blush;
    p.zzz = zzz;
    portENTER_CRITICAL(&poseLock);
    remotePose = p;
    portEXIT_CRITICAL(&poseLock);
    lastPoseMs = millis();
  } else if (sscanf(line, "H %f %f", &a, &b) == 2) {
    pan.setTarget(a, PAN_LIMIT_DEG);
  } else if (sscanf(line, "E %15s", name) == 1) {
    int expr = parseExpr(name);
    if (expr >= 0) currentExpr = expr;
  } else if (sscanf(line, "C %d", &on) == 1) {
    streaming = on != 0;
  } else if (line[0] == 'Z') {
    pan.zero();
  } else if (line[0] == '?') {
    replyHaro = true;
  }
}

static void pollSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      lineBuf[lineLen] = 0;
      if (lineLen) handleLine(lineBuf);
      lineLen = 0;
    } else if (lineLen < SERIAL_LINE_MAX - 1) {
      lineBuf[lineLen++] = c;
    }
  }
}

// งานจับเวลา servo แยกจากการวาดจอและการส่งภาพ ซึ่งแต่ละอย่างใช้เวลาหลายสิบมิลลิวินาที
static void controlTask(void*) {
  uint32_t last = micros();
  for (;;) {
    pollSerial();
    uint32_t now = micros();
    float dt = (now - last) / 1e6f;
    last = now;
    pan.update(dt);
    currentPan = pan.angle();
    vTaskDelay(pdMS_TO_TICKS(CONTROL_PERIOD_MS));
  }
}

// งานนี้เขียนลง Serial คนเดียว ข้อความจึงไม่แทรกกลางภาพ
static void sendTask(void*) {
  for (;;) {
    if (replyHaro) {
      replyHaro = false;
      Serial.print("HARO\n");
    }
    if (streaming && millis() - lastRxMs > CAM_IDLE_STOP_MS) streaming = false;
    if (!streaming || !cameraReady) {
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
      // fb_get รอได้นานหลายวินาทีก่อนคืน NULL ไม่ได้ภาพครั้งเดียวก็ถือว่ากล้องค้าง เปิดใหม่เลย
      cameraReady = cameraRestart();
      Serial.print(cameraReady ? "haro: camera stalled, restarted\n" : "haro: camera restart failed\n");
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }
    Serial.printf("\nJ %u %.1f\n", (unsigned)fb->len, (float)currentPan);   // ขึ้นบรรทัดใหม่ก่อน ให้คอมหาหัวภาพเจอแม้ภาพก่อนหน้าเสีย
    Serial.write(fb->buf, fb->len);
    esp_camera_fb_return(fb);
  }
}

void setup() {
  Serial.setTxBufferSize(4096);
  Serial.begin(SERIAL_BAUD);
  pan.begin();
  // เปิดกล้องก่อนจอ กล้องต้องใช้ RAM ภายในสำหรับ DMA ส่วนจอย้ายไป PSRAM ได้
  cameraReady = cameraBegin();
  if (!cameraReady) Serial.print("haro: camera init failed\n");
  faceReady = face.begin();
  if (!faceReady) Serial.print("haro: no memory for screen\n");
  // บอกสาเหตุที่บอร์ดเพิ่งเริ่มใหม่ BROWNOUT = ไฟตก (มักเป็นเพราะ servo ดึงไฟ)
  static const char* const REASONS[] = {"UNKNOWN", "POWERON", "EXT", "SW", "PANIC", "INT_WDT",
                                        "TASK_WDT", "WDT", "DEEPSLEEP", "BROWNOUT", "SDIO"};
  int reason = esp_reset_reason();
  Serial.printf("haro: reset reason %s\n", reason >= 0 && reason <= 10 ? REASONS[reason] : "?");
  Serial.print("HARO READY\n");
  xTaskCreatePinnedToCore(controlTask, "control", 4096, nullptr, 3, nullptr, 0);
  xTaskCreatePinnedToCore(sendTask, "send", 4096, nullptr, 1, nullptr, 0);
}

void loop() {
  if (!faceReady) {
    delay(FRAME_PERIOD_MS);
    return;
  }
  uint32_t start = millis();
  Pose p;
  if (lastPoseMs && (int32_t)(start - lastPoseMs) < (int32_t)POSE_TIMEOUT_MS) {
    portENTER_CRITICAL(&poseLock);
    p = remotePose;
    portEXIT_CRITICAL(&poseLock);
  } else {
    p = face.idlePose((Expr)currentExpr, currentPan, start);
  }
  face.draw(p, start);
  uint32_t spent = millis() - start;
  if (spent < FRAME_PERIOD_MS) delay(FRAME_PERIOD_MS - spent);
}
