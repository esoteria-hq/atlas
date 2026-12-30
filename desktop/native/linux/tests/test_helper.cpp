#include <cassert>
#include <chrono>
#include <cmath>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include "../atspi_dbus.hpp"
#include "../base64.hpp"
#include "../canvas.hpp"
#include "../jpeg_enc.hpp"
#include "../json.hpp"
#include "../keys.hpp"
#include "../screen_rects.hpp"
#include "../worker.hpp"

namespace {

int g_passed = 0;

void check(bool cond, const char* name) {
  if (!cond) {
    std::cerr << "FAIL  " << name << "\n";
    std::exit(1);
  }
  ++g_passed;
  std::cout << "PASS  " << name << "\n";
}

void test_json() {
  using atlas::Json;
  auto obj = Json::parse(R"({"cmd":"app-type","pid":123,"ok":true,"n":3.5,"u":"\u00e9\uD83D\uDE00"})");
  check(obj.has_value() && obj->is_object(), "json parses object with escapes and surrogate pair");
  check(obj->get("cmd")->s == "app-type", "json reads string field");
  check(obj->get("pid")->is_int() && obj->get("pid")->i == 123, "json distinguishes int");
  check(obj->get("ok")->is_bool() && !obj->get("ok")->is_int(), "json distinguishes bool from int");
  check(std::abs(obj->get("n")->as_double() - 3.5) < 1e-9, "json parses double");
  // "\u00e9" = C3 A9, "\U0001F600" = F0 9F 98 80
  std::string expected_u = "\xC3\xA9\xF0\x9F\x98\x80";
  check(obj->get("u")->s == expected_u, "json decodes UTF-16 surrogate pair to UTF-8");

  check(!Json::parse("not json").has_value(), "json rejects bare word");
  check(!Json::parse(R"({"a":1} trailing)").has_value(), "json rejects trailing garbage");
  check(!Json::parse(R"({"a": "\uD800"})").has_value(), "json rejects lone surrogate");

  auto roundtrip = Json::parse(obj->dump());
  check(roundtrip.has_value() && roundtrip->get("u")->s == expected_u,
        "json dump/parse roundtrips UTF-8");
}

void test_keys() {
  using atlas::kControlMask;
  using atlas::kMod1Mask;
  using atlas::kMod4Mask;
  using atlas::kShiftMask;
  using atlas::parse_key_combo;

  auto ret = parse_key_combo("Return");
  check(ret.has_value() && ret->keysym == 0xff0d && ret->modifiers == 0, "keys maps Return");

  auto enter = parse_key_combo("KP_Enter");
  check(enter.has_value() && enter->keysym == 0xff8d, "keys maps KP_Enter ignoring underscore");

  auto chord = parse_key_combo("cmd+shift+s");
  check(chord.has_value() && chord->keysym == 's' && chord->modifiers == (kMod4Mask | kShiftMask),
        "keys maps cmd+shift+s");

  auto cap = parse_key_combo("Z");
  check(cap.has_value() && cap->keysym == 'Z' && cap->modifiers == kShiftMask,
        "keys adds shift for uppercase letter");

  auto ctrl_alt_f5 = parse_key_combo("ctrl+opt+F5");
  check(ctrl_alt_f5.has_value() && ctrl_alt_f5->keysym == 0xffc2 &&
            ctrl_alt_f5->modifiers == (kControlMask | kMod1Mask),
        "keys maps ctrl+opt+F5");

  auto plus = parse_key_combo("ctrl++");
  check(plus.has_value() && plus->keysym == '+' && plus->modifiers == kControlMask,
        "keys maps ctrl++");

  auto f12 = parse_key_combo("F12");
  check(f12.has_value() && f12->keysym == 0xffc9 && f12->modifiers == 0, "keys maps F12");

  check(!parse_key_combo("f0").has_value(), "keys rejects f0");
  check(!parse_key_combo("f13").has_value(), "keys rejects f13");
  check(!parse_key_combo("f999999999999").has_value(),
        "keys rejects oversized function key without throwing");
  check(!parse_key_combo("ctrl+f999999999999").has_value(),
        "keys rejects oversized function key combo without throwing");
  check(!parse_key_combo("cmd+nosuchkey").has_value(), "keys rejects unknown key");
  check(!parse_key_combo("hyper+a").has_value(), "keys rejects unknown modifier");
  check(!parse_key_combo("").has_value(), "keys rejects empty key");
}

void test_canvas_and_jpeg() {
  using atlas::CanvasTransform;
  using atlas::kCanvasHeight;
  using atlas::kCanvasWidth;
  using atlas::Rect;
  using atlas::render_to_canvas;

  // 800x600 window -> limited by height (800/600 = 1.3333 -> drawn 1067x800, black on right)
  auto t = CanvasTransform::for_window(800, 600);
  check(std::abs(t.scale - (800.0 / 600.0)) < 1e-6, "canvas computes height-limited scale");
  check(t.drawn_height == 800 && t.drawn_width == 1067, "canvas computes drawn rect");
  check(t.is_inside_drawn(0, 0) && t.is_inside_drawn(1066, 799), "canvas accepts inside points");
  check(!t.is_inside_drawn(1067, 400) && !t.is_inside_drawn(1279, 799),
        "canvas rejects letterbox points");

  double cx = 0.0, cy = 0.0;
  check(t.resolve_element_point(false, Rect{}, cx, cy) && std::abs(cx - 533.5) < 1e-6 &&
            std::abs(cy - 400.0) < 1e-6,
        "frameless element resolves to drawn window centre");
  check(t.resolve_element_point(true, Rect{100, 200, 40, 20}, cx, cy) &&
            std::abs(cx - 120.0) < 1e-6 && std::abs(cy - 210.0) < 1e-6,
        "framed element resolves to frame centre");
  check(!t.resolve_element_point(true, Rect{1100, 100, 20, 20}, cx, cy),
        "offscreen element fails resolve_element_point");

  // Fill source with solid red (255, 0, 0), verify canvas has red inside and black in letterbox.
  std::vector<uint8_t> src(800 * 600 * 3, 0);
  for (size_t i = 0; i < 800 * 600; ++i) src[i * 3] = 240;
  auto canvas = render_to_canvas(src.data(), 800, 600, t);
  check(canvas.size() == static_cast<size_t>(kCanvasWidth) * kCanvasHeight * 3,
        "canvas buffer is 1280x800 RGB");
  size_t inside_idx = (100 * kCanvasWidth + 100) * 3;
  size_t pad_idx = (100 * kCanvasWidth + 1200) * 3;
  check(canvas[inside_idx] == 240 && canvas[inside_idx + 1] == 0, "canvas draws window pixels");
  check(canvas[pad_idx] == 0 && canvas[pad_idx + 1] == 0 && canvas[pad_idx + 2] == 0,
        "canvas pads outside drawn window with black");

  auto jpg = atlas::encode_jpeg_rgb(canvas.data(), kCanvasWidth, kCanvasHeight, 80);
  check(jpg.size() > 100 && jpg[0] == 0xFF && jpg[1] == 0xD8 &&
            jpg[jpg.size() - 2] == 0xFF && jpg[jpg.size() - 1] == 0xD9,
        "jpeg has valid SOI and EOI markers");

  // Verify SOF0 reports exact 1280x800 dimensions.
  int w = 0, h = 0;
  for (size_t i = 2; i + 9 < jpg.size();) {
    if (jpg[i] != 0xFF) break;
    uint8_t marker = jpg[i + 1];
    uint16_t len = static_cast<uint16_t>((jpg[i + 2] << 8) | jpg[i + 3]);
    if (marker == 0xC0) {
      h = (jpg[i + 5] << 8) | jpg[i + 6];
      w = (jpg[i + 7] << 8) | jpg[i + 8];
      break;
    }
    i += 2 + len;
  }
  check(w == kCanvasWidth && h == kCanvasHeight, "jpeg SOF0 header matches 1280x800");
  check(!atlas::base64_encode(jpg).empty(), "base64 encodes jpeg");
}

void test_request_budget() {
  using namespace std::chrono;
  auto before = steady_clock::now();
  atlas::RequestBudget def;
  auto after = steady_clock::now();
  check(def.cancelled != nullptr, "default RequestBudget initializes cancelled flag");
  check(def.started >= before && def.started <= after,
        "default RequestBudget initializes started to now");
  check(def.expired(), "default RequestBudget reports expired without crashing");
  check(def.remaining_ms() == 0, "default RequestBudget reports zero remaining_ms");

  atlas::RequestBudget nulled;
  nulled.deadline = steady_clock::now() + milliseconds(500);
  nulled.cancelled.reset();
  check(!nulled.expired() && nulled.remaining_ms() > 0,
        "RequestBudget tolerates null cancelled pointer");

  auto timed = atlas::RequestBudget::for_duration(milliseconds(500));
  check(timed.cancelled != nullptr && !timed.expired() && timed.remaining_ms() > 0 &&
            timed.deadline - timed.started == milliseconds(500),
        "RequestBudget::for_duration sets started, deadline, and cancel flag");
  timed.cancelled->store(true, std::memory_order_release);
  check(timed.expired() && timed.remaining_ms() == 0,
        "RequestBudget::for_duration honors cancellation");

  auto with_null = atlas::RequestBudget::for_duration(milliseconds(500), nullptr);
  check(with_null.cancelled != nullptr && !with_null.expired(),
        "RequestBudget::for_duration replaces null cancel flag");
}

void test_pid_worker_timeouts() {
  using namespace std::chrono;
  // Use fast 200ms budget + 50ms grace in unit test so tests stay quick.
  atlas::PidWorkerPool pool(milliseconds(200), milliseconds(50));

  bool committed = false;
  auto fast = pool.run(100, 1, [&](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    return {atlas::ok_reply(), [&]() { committed = true; }};
  });
  check(fast.get("ok")->b && committed, "worker commits fast request");

  // Hung request on PID 100 blocks for 550ms -> times out at ~250ms with automation_failed.
  bool late_committed = false;
  auto t0 = steady_clock::now();
  auto hung = pool.run(100, 1, [&](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    std::this_thread::sleep_for(milliseconds(550));
    return {atlas::ok_reply(), [&]() { late_committed = true; }};
  });
  auto elapsed = duration_cast<milliseconds>(steady_clock::now() - t0).count();
  check(hung.get("ok")->b == false && hung.get("error")->s == "automation_failed",
        "hung worker returns automation_failed");
  check(elapsed >= 180 && elapsed < 500, "hung worker returns near budget+grace");

  // Immediate follow-up to PID 100 returns app_not_responding at once.
  auto t1 = steady_clock::now();
  auto second = pool.run(100, 1, [](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    return {atlas::ok_reply(), {}};
  });
  auto second_ms = duration_cast<milliseconds>(steady_clock::now() - t1).count();
  check(second.get("ok")->b == false && second.get("error")->s == "app_not_responding" &&
            second_ms < 100,
        "follow-up to hung PID answers app_not_responding immediately");

  // Meanwhile another PID (200) or same PID with different start_time (reused PID) still answers!
  auto other = pool.run(200, 1, [](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    return {atlas::ok_reply(), {}};
  });
  check(other.get("ok")->b == true, "other PID still answers while PID 100 is hung");

  auto reused = pool.run(100, 2, [](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    return {atlas::ok_reply(), {}};
  });
  check(reused.get("ok")->b == true, "reused PID with new start_time is not blocked");

  // Wait for hung thread to finish and confirm late commit never ran and PID 100 recovers.
  std::this_thread::sleep_for(milliseconds(400));
  check(!late_committed, "timed-out worker never commits state");
  auto recovered = pool.run(100, 1, [](const atlas::RequestBudget&) -> atlas::WorkerOutcome {
    return {atlas::ok_reply(), {}};
  });
  check(recovered.get("ok")->b == true, "PID 100 recovers once hung worker exits");
}

void test_exposed_atlas_rects() {
  using atlas::exposed_atlas_rects;
  using atlas::Rect;
  using atlas::X11StackWindow;

  const Rect atlas_win{100, 50, 800, 600};
  const Rect spotify_front{0, 0, 1200, 800};

  // Fully covered by a foreground app -> nothing masked.
  auto fully_covered = exposed_atlas_rects(
      {atlas_win}, 42, {X11StackWindow{99, spotify_front}, X11StackWindow{42, atlas_win}});
  check(fully_covered.empty(), "z-order subtraction clears Atlas rect covered by foreground app");

  // Partially covered on the left -> only the exposed right strip stays masked.
  auto partial = exposed_atlas_rects(
      {atlas_win}, 42,
      {X11StackWindow{99, Rect{0, 0, 500, 800}}, X11StackWindow{42, atlas_win}});
  check(partial.size() == 1 && partial[0].x == 500 && partial[0].width == 400 &&
            partial[0].y == 50 && partial[0].height == 600,
        "z-order subtraction leaves only exposed Atlas corner");

  // No atlas_pid or unmatched rect -> fails closed to original rect.
  auto no_pid = exposed_atlas_rects({atlas_win}, std::nullopt, {X11StackWindow{99, spotify_front}});
  check(no_pid.size() == 1 && no_pid[0].x == 100, "missing atlas_pid fails closed");
  auto unmatched = exposed_atlas_rects({atlas_win}, 42, {X11StackWindow{99, spotify_front}});
  check(unmatched.size() == 1 && unmatched[0].x == 100, "unmatched Atlas rect fails closed");
}

void test_atspi_missing_symbols_does_not_cache_broken_handle() {
  atlas::AtspiClient client(std::nullopt);
  check(!client.probe("unix:path=/tmp/atlas-missing-dbus"),
        "atspi probe fails cleanly when opened handle lacks dbus symbols");
  check(!client.probe("unix:path=/tmp/atlas-missing-dbus"),
        "atspi repeated probe fails cleanly without dereferencing null dbus symbols");
}

}  // namespace

int main() {
  test_json();
  test_keys();
  test_canvas_and_jpeg();
  test_request_budget();
  test_pid_worker_timeouts();
  test_exposed_atlas_rects();
  test_atspi_missing_symbols_does_not_cache_broken_handle();
  std::cout << "All " << g_passed << " Linux helper unit tests passed.\n";
  return 0;
}
