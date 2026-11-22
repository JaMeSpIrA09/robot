// กล้อง OV2640 ของ ESP32-CAM (AI-Thinker) ถ่าย JPEG ไว้ส่งให้ haro-laptop หาหน้า
#pragma once

#include <Arduino.h>

#include "config.h"
#include "esp_camera.h"

// ขากล้องมาตรฐานของ AI-Thinker
inline bool cameraBegin() {
  camera_config_t c = {};
  c.pin_pwdn = 32;
  c.pin_reset = -1;
  c.pin_xclk = 0;
  c.pin_sccb_sda = 26;
  c.pin_sccb_scl = 27;
  c.pin_d7 = 35;
  c.pin_d6 = 34;
  c.pin_d5 = 39;
  c.pin_d4 = 36;
  c.pin_d3 = 21;
  c.pin_d2 = 19;
  c.pin_d1 = 18;
  c.pin_d0 = 5;
  c.pin_vsync = 25;
  c.pin_href = 23;
  c.pin_pclk = 22;
  c.xclk_freq_hz = 10000000;       // 10 MHz ใช้ PSRAM น้อยกว่า 20 MHz กล้องค้างน้อยลงเมื่อจอใช้ PSRAM ด้วย
  c.ledc_timer = LEDC_TIMER_0;      // servo จึงต้องใช้ LEDC ช่อง 2 ขึ้นไป (timer 1)
  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = CAM_FRAMESIZE;
  c.jpeg_quality = CAM_JPEG_QUALITY;
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;   // เอาภาพล่าสุดเสมอ ภาพไม่ค้างเมื่อส่งช้ากว่าที่ถ่าย
  if (esp_camera_init(&c) != ESP_OK) return false;
  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    s->set_hmirror(s, CAM_HMIRROR);
    s->set_vflip(s, CAM_VFLIP);
  }
  return true;
}

// กล้องค้าง (ไม่ส่งภาพ) ให้ปิดแล้วเปิดใหม่
inline bool cameraRestart() {
  esp_camera_deinit();
  delay(100);
  return cameraBegin();
}
