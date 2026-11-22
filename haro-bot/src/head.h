// ควบคุม servo หนึ่งตัว
#pragma once

#include <Arduino.h>

#include "config.h"

constexpr int SERVO_HZ = 50;
constexpr int SERVO_BITS = 14;

class Joint {
 public:
  explicit Joint(const ServoConfig& cfg) : cfg_(cfg) {}

  void begin() {
    ledcSetup(cfg_.channel, SERVO_HZ, SERVO_BITS);
    ledcAttachPin(cfg_.pin, cfg_.channel);
#if SERVO_CONTINUOUS
    stop();
#else
    writeUs(cfg_.centerUs);
#endif
  }

  void setTarget(float deg, float limit) { target_ = constrain(deg, -limit, limit); }

  // เจ้าของจัดหัวให้ตรงด้วยมือแล้วบอกว่าตรงนี้คือศูนย์
  void zero() {
    angle_ = 0;
    target_ = 0;
  }

  void update(float dt) {
#if SERVO_CONTINUOUS
    // ไม่มี feedback จึงใช้แค่ "หมุนความเร็วเดียว" กับ "หยุด" เพื่อให้กะมุมจากเวลาได้แม่นที่สุด
    float error = target_ - angle_;
    if (fabsf(error) <= STOP_TOLERANCE_DEG) {
      stop();
      return;
    }
    int dir = error > 0 ? 1 : -1;
    float dps = dir > 0 ? cfg_.dpsPlus : cfg_.dpsMinus;
    writeUs(cfg_.centerUs + dir * cfg_.sign * cfg_.cruiseUs);
    float step = min(dps * dt, fabsf(error));
    angle_ += dir * step;
#else
    float maxStep = POSITIONAL_DPS * dt;
    angle_ += constrain(target_ - angle_, -maxStep, maxStep);
    writeUs(cfg_.centerUs + cfg_.sign * angle_ * POSITIONAL_US_PER_DEG);
#endif
  }

  float angle() const { return angle_; }

 private:
  void writeUs(int us) {
    ledcWrite(cfg_.channel, (uint32_t)us * (1 << SERVO_BITS) / (1000000 / SERVO_HZ));
  }

  // หยุดส่งพัลส์ servo จะนิ่งสนิท แม้ค่า center ไม่ตรงเป๊ะ
  void stop() { ledcWrite(cfg_.channel, 0); }

  const ServoConfig cfg_;
  float angle_ = 0;
  float target_ = 0;
};
