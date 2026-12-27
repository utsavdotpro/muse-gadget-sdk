# Copyright (c) Meta Platforms, Inc. and affiliates.
# Licensed under the Apache License, Version 2.0.

"""Verify the puck home clock formatting, hide-hints guard, and top-band geometry."""

import math
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PamHomeClockTest(unittest.TestCase):
    def test_clock_format_and_minute_key(self):
        ui = (ROOT / "components/muse/muse_ui.c").read_text()
        start = ui.index("static bool home_clock_format(")
        end = ui.index("static void update_home_clock(")
        func = ui[start:end]

        code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
''' + func + r'''
int main(void) {
    char date[24] = "stale", time_s[8] = "99:99";
    int key1 = 999, key2 = 999;

    /* Unset clock clears outputs and returns false. */
    struct tm tm = {0};
    assert(!home_clock_format(false, &tm, date, sizeof(date), time_s, sizeof(time_s), &key1));
    assert(date[0] == '\0' && time_s[0] == '\0' && key1 == -1);
    assert(!home_clock_format(true, NULL, date, sizeof(date), time_s, sizeof(time_s), &key1));

    /* Sun 27 Dec 2026 18:46:59 -> "Sun 27 Dec" + "18:46" (no seconds). */
    tm.tm_year = 126;
    tm.tm_mon = 11;
    tm.tm_mday = 27;
    tm.tm_yday = 360;
    tm.tm_wday = 0;
    tm.tm_hour = 18;
    tm.tm_min = 46;
    tm.tm_sec = 59;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key1));
    assert(strcmp(date, "Sun 27 Dec") == 0);
    assert(strcmp(time_s, "18:46") == 0);
    assert(strlen(time_s) == 5);
    assert(key1 > 0);

    /* Same minute, different second -> same minute key. */
    tm.tm_sec = 0;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key2));
    assert(key2 == key1);

    /* Next minute -> new minute key, updated HH:MM. */
    tm.tm_min = 47;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key2));
    assert(strcmp(time_s, "18:47") == 0);
    assert(key2 == key1 + 1);

    /* Single-digit day collapses %e double space: "Thu  8 Oct" -> "Thu 8 Oct". */
    tm.tm_mon = 9;
    tm.tm_mday = 8;
    tm.tm_yday = 280;
    tm.tm_wday = 4;
    tm.tm_hour = 0;
    tm.tm_min = 5;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key1));
    assert(strcmp(date, "Thu 8 Oct") == 0);
    assert(strcmp(time_s, "00:05") == 0);

    /* Day rollover at midnight changes minute key. */
    tm.tm_yday = 281;
    tm.tm_mday = 9;
    tm.tm_wday = 5;
    tm.tm_hour = 0;
    tm.tm_min = 0;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key2));
    assert(key2 != key1);

    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "t.c"
            exe = Path(tmp) / "t"
            src.write_text(code)
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run(cc + ["-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_profile_flags_and_top_band_geometry(self):
        cfg = (ROOT / "devices/sdkconfig.pam-puck").read_text()
        self.assertIn("CONFIG_MUSE_PAM_HOME_CLOCK=y", cfg)
        self.assertIn("CONFIG_MUSE_AVATAR_CANVAS_PX=384", cfg)
        self.assertIn("CONFIG_MUSE_AVATAR_FULL_BLEED=y", cfg)

        ui = (ROOT / "components/muse/muse_ui.c").read_text()
        # Wake forces clock refresh immediately.
        self.assertIn("update_home_clock(s_home_clock_paired, true);", ui)
        # Side mic/power hints are skipped while build_speaker stays active.
        self.assertIn("hide side mic and power icons; physical controls and speaker stay", ui)
        self.assertIn("build_speaker(face, spk_x, spk_y);", ui)
        # No patchy LV_OPA_80 strips in the PAM home header.
        self.assertIn("lv_obj_set_style_bg_opa(s_clock_row, LV_OPA_TRANSP, 0);", ui)
        self.assertIn("lv_obj_set_style_bg_opa(s_state_lbl, LV_OPA_TRANSP, 0);", ui)

        # Geometry check against the 466x466 round display, 384px bottom canvas, and swollen speaker.
        def const(name):
            prefix = f"#define {name} "
            for line in ui.splitlines():
                if line.startswith(prefix):
                    return int(line[len(prefix):].strip())
            raise AssertionError(f"missing {name}")

        status_y = const("PAM_HOME_STATUS_Y")
        clock_y = const("PAM_HOME_CLOCK_Y")
        state_y_clock = const("PAM_HOME_STATE_Y_CLOCK")
        avatar_top = (466 - 384)  # 82
        ring_in = 466 // 2 - 10   # 223
        spk_r = (64 + 8) // 2     # 36
        spk_y = -ring_in * 5 // 8
        spk_top_swollen = 466 // 2 + spk_y - spk_r  # 57

        # Clean vertical ordering inside the 82px black band above the avatar.
        self.assertLess(status_y + 14, clock_y + 1)
        self.assertLessEqual(clock_y + 23, spk_top_swollen)
        self.assertLess(clock_y + 23, state_y_clock)
        self.assertLess(state_y_clock + 19, avatar_top)

        # Safe chords inside the inner ring at the clock row.
        dy = 466 // 2 - clock_y
        ring_chord = 2 * math.sqrt(ring_in * ring_in - dy * dy)
        self.assertGreater(ring_chord, 180)

    def test_sntp_offset_precedence_and_utc_conversion(self):
        clock_src = (ROOT / "components/muse/muse_clock.c").read_text()
        valid_after = next(
            line for line in clock_src.splitlines() if line.startswith("#define CLOCK_VALID_AFTER_MS ")
        )
        helpers = clock_src[
            clock_src.index("static bool clock_sntp_valid_ms("):clock_src.index("static void on_sntp_sync(")
        ]
        ui_src = (ROOT / "components/muse/muse_ui.c").read_text()
        fmt = ui_src[ui_src.index("static bool home_clock_format("):ui_src.index("static void update_home_clock(")]

        code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
''' + valid_after + "\n" + helpers + "\n" + fmt + r'''
static void assert_local(int64_t unix_ms, int16_t offset_min, const char *want_date, const char *want_time) {
    assert(clock_sntp_valid_ms(unix_ms));
    time_t local = (time_t)(unix_ms / 1000) + (time_t)offset_min * 60;
    struct tm tm;
    gmtime_r(&local, &tm);
    char date[24], time_s[8];
    int key = -1;
    assert(home_clock_format(true, &tm, date, sizeof(date), time_s, sizeof(time_s), &key));
    assert(strcmp(date, want_date) == 0);
    assert(strcmp(time_s, want_time) == 0);
    assert(key > 0);
}

int main(void) {
    /* Reject unset / pre-2024 NTP timestamps. */
    assert(!clock_sntp_valid_ms(0));
    assert(!clock_sntp_valid_ms(1704067199999LL));
    assert(clock_sntp_valid_ms(1704067200000LL));

    /* Precedence: explicit saved/phone/console offset wins over fallback default. */
    assert(clock_sntp_should_apply_default(false));
    assert(!clock_sntp_should_apply_default(true));

    /* 2026-12-27 11:46:59 UTC */
    const int64_t sun_1146_utc_ms = 1798372019000LL;
    assert_local(sun_1146_utc_ms, 420, "Sun 27 Dec", "18:46");   /* Asia/Bangkok UTC+7 */
    assert_local(sun_1146_utc_ms, 0, "Sun 27 Dec", "11:46");     /* Explicit UTC+0 preserved */
    assert_local(sun_1146_utc_ms, -300, "Sun 27 Dec", "06:46");  /* Negative offset */

    /* 2026-12-26 17:05:00 UTC rolls into Sunday midnight in UTC+7. */
    const int64_t sat_1705_utc_ms = 1798304700000LL;
    assert_local(sat_1705_utc_ms, 420, "Sun 27 Dec", "00:05");
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "t.c"
            exe = Path(tmp) / "t"
            src.write_text(code)
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run(cc + ["-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

        # Static checks for SNTP profile, fallback server, reconnect restart, and non-blocking setup.
        cfg = (ROOT / "devices/sdkconfig.pam-puck").read_text()
        self.assertIn("CONFIG_MUSE_PAM_SNTP_SYNC=y", cfg)
        self.assertIn("CONFIG_MUSE_PAM_CLOCK_UTC_OFFSET_MIN=420", cfg)
        self.assertIn("CONFIG_LWIP_SNTP_MAX_SERVERS=2", cfg)
        self.assertIn("CONFIG_LWIP_SNTP_UPDATE_DELAY=3600000", cfg)
        self.assertIn('ESP_SNTP_SERVER_LIST("pool.ntp.org", "time.google.com")', clock_src)
        self.assertIn("cfg.wait_for_sync = false;", clock_src)
        self.assertIn("esp_sntp_restart();", clock_src)
        self.assertIn("explicit_offset", clock_src)
        self.assertIn("muse_clock_sntp_tick(w.state == MUSE_WIFI_CONNECTED)", ui_src)
        self.assertIn("muse_clock_sntp_drain()", ui_src)
        doc = (ROOT / "docs/pam-puck.md").read_text()
        self.assertIn("pool.ntp.org", doc)
        self.assertIn("time.google.com", doc)
        self.assertIn("Asia/Bangkok", doc)
        self.assertIn("420", doc)


if __name__ == "__main__":
    unittest.main()
