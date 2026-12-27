# Copyright (c) Meta Platforms, Inc. and affiliates.
# Licensed under the Apache License, Version 2.0.

"""Verify Wave Charm Settings home equal-bubble honeycomb (mock v4)."""

import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HC_HEADER = ROOT / "components/muse/muse_settings_honeycomb.h"


class SettingsHoneycombTest(unittest.TestCase):
    def _run_c(self, body: str) -> None:
        code = f"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include "{HC_HEADER}"

{body}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "hc_test.c"
            exe = Path(tmp) / "hc_test"
            src.write_text(code)
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run(
                cc + ["-Wall", "-Wextra", "-Werror", str(src), "-lm", "-o", str(exe)],
                check=True,
            )
            subprocess.run([str(exe)], check=True)

    def test_geometry_scaling_and_hex_symmetry(self):
        self._run_c(r"""
int main(void) {
    /* Exact mock v4 geometry at 466 px. */
    muse_hc_geom_t g;
    muse_hc_geom_init(&g, 466, 466);
    assert(g.bubble_px == 119);
    assert(g.pitch_x == 140);
    assert(g.pitch_y == 122);
    assert(g.pitch_x - g.bubble_px == 21);
    assert(g.icon_px == 54);
    assert(g.icon_px >= 52 && g.icon_px <= 56);
    assert(g.edge_swipe_px == 28);

    /* Proportional scaling for other round boards. */
    muse_hc_geom_t g412, g360, g240;
    muse_hc_geom_init(&g412, 412, 412);
    assert(g412.bubble_px == 105);
    assert(g412.pitch_x == 124);
    assert(g412.pitch_y == 108);
    assert(g412.icon_px == 48);
    assert(g412.edge_swipe_px == 25);

    muse_hc_geom_init(&g360, 360, 360);
    assert(g360.bubble_px == 92);
    assert(g360.pitch_x == 108);
    assert(g360.pitch_y == 94);
    assert(g360.icon_px == 42);
    assert(g360.edge_swipe_px == 22);

    muse_hc_geom_init(&g240, 240, 240);
    assert(g240.bubble_px == 61);
    assert(g240.pitch_x == 72);
    assert(g240.pitch_y == 63);
    assert(g240.edge_swipe_px == 16); /* minimum floor */

    /* Slot 0 is dead centre. */
    int x0, y0;
    muse_hc_slot_pos(&g, 0, &x0, &y0);
    assert(x0 == 0 && y0 == 0);

    /* All axial slots are unique and strictly follow x = pitch_x*(q + r/2), y = pitch_y*r. */
    for (int i = 0; i < MUSE_HC_MAX_SLOTS; i++) {
        int q = MUSE_HC_SLOTS[i].q;
        int r = MUSE_HC_SLOTS[i].r;
        int xi, yi;
        muse_hc_slot_pos(&g, i, &xi, &yi);
        assert(xi == (int)nearbyint(g.pitch_x * (q + 0.5 * r)));
        assert(yi == g.pitch_y * r);
        for (int j = i + 1; j < MUSE_HC_MAX_SLOTS; j++) {
            assert(!(MUSE_HC_SLOTS[i].q == MUSE_HC_SLOTS[j].q &&
                     MUSE_HC_SLOTS[i].r == MUSE_HC_SLOTS[j].r));
        }
    }

    /* Ring 1 neighbours are equidistant (~140-140.7 px) and symmetric about origin. */
    double min_d = 1e9, max_d = 0;
    for (int i = 1; i <= 6; i++) {
        int xi, yi;
        muse_hc_slot_pos(&g, i, &xi, &yi);
        double d = hypot(xi, yi);
        if (d < min_d) min_d = d;
        if (d > max_d) max_d = d;
        /* Opposite slot in ring 1 is exact negation. */
        int opp = 1 + ((i - 1 + 3) % 6);
        int xo, yo;
        muse_hc_slot_pos(&g, opp, &xo, &yo);
        assert(xo == -xi && yo == -yi);
    }
    assert(min_d >= 139.9 && max_d <= 141.0);
    assert(max_d - min_d < 1.0);

    /* Ring 2 inner midpoints sit at ~243 px (peeking around 233 px radius), symmetric. */
    for (int i = 7; i <= 12; i++) {
        int xi, yi, xo, yo;
        muse_hc_slot_pos(&g, i, &xi, &yi);
        int opp = 7 + ((i - 7 + 3) % 6);
        muse_hc_slot_pos(&g, opp, &xo, &yo);
        assert(xo == -xi && yo == -yi);
        double d = hypot(xi, yi);
        assert(d >= 242.0 && d <= 245.0);
    }

    /* Ring 2 outer corners sit strictly outside ring 2 inner midpoints (~280-282 px). */
    for (int i = 13; i <= 18; i++) {
        int xi, yi, xo, yo;
        muse_hc_slot_pos(&g, i, &xi, &yi);
        int opp = 13 + ((i - 13 + 3) % 6);
        muse_hc_slot_pos(&g, opp, &xo, &yo);
        assert(xo == -xi && yo == -yi);
        double d = hypot(xi, yi);
        assert(d >= 279.0 && d <= 282.0);
    }

    /* Centre-out hex ring monotonicity across the entire slot table. */
    int prev_ring = 0;
    for (int i = 0; i < MUSE_HC_MAX_SLOTS; i++) {
        int q = MUSE_HC_SLOTS[i].q;
        int r = MUSE_HC_SLOTS[i].r;
        int s = -q - r;
        int ring = (abs(q) + abs(r) + abs(s)) / 2;
        assert(ring >= prev_ring);
        prev_ring = ring;
    }
    return 0;
}
""")

    def test_reflow_and_bounds(self):
        self._run_c(r"""
static void assert_no_holes(const int *slots, int count, int expected_vis) {
    int seen[MUSE_HC_MAX_SLOTS] = {0};
    int vis = 0;
    for (int i = 0; i < count; i++) {
        if (slots[i] >= 0) {
            assert(slots[i] < expected_vis);
            assert(!seen[slots[i]]);
            seen[slots[i]] = 1;
            vis++;
        }
    }
    assert(vis == expected_vis);
    for (int s = 0; s < expected_vis; s++) {
        assert(seen[s] == 1);
    }
}

int main(void) {
    /* Indices: 0=Sound, 1=Display, 2=Watch face, 3=Battery, 4=Wi-Fi, 5=Bluetooth,
     * 6=Talk, 7=Avatar, 8=Muse, 9=About, 10=Power off, 11=Restart, 12=Developer,
     * 13=Chat, 14=Run apps, 15=Apps */
    enum { N = 16 };
    bool vis[N];
    int slots[N];

    /* Initial pam-puck-like visibility: Watch face, Developer, Apps hidden. */
    for (int i = 0; i < N; i++) vis[i] = true;
    vis[2] = false;  /* Watch face */
    vis[12] = false; /* Developer */
    vis[15] = false; /* Apps */
    int n1 = muse_hc_assign_slots(vis, N, slots);
    assert(n1 == 13);
    assert_no_holes(slots, N, 13);
    assert(slots[0] == 0);  /* Sound at centre */
    assert(slots[1] == 1);  /* Display */
    assert(slots[2] == -1); /* Watch face hidden */
    assert(slots[3] == 2);  /* Battery fills slot 2 immediately */

    /* Developer turns on -> slots stay packed with no hole (only Watch face is hidden before it). */
    vis[12] = true;
    int n2 = muse_hc_assign_slots(vis, N, slots);
    assert(n2 == 14);
    assert_no_holes(slots, N, 14);
    assert(slots[12] == 11);
    assert(slots[13] == 12);

    /* Watch face becomes available -> inserts at slot 2, shifts outer items cleanly. */
    vis[2] = true;
    int n3 = muse_hc_assign_slots(vis, N, slots);
    assert(n3 == 15);
    assert_no_holes(slots, N, 15);
    assert(slots[2] == 2);
    assert(slots[3] == 3);

    /* Run apps turned on -> Apps bubble appears in contiguous outer slot. */
    vis[15] = true;
    int n4 = muse_hc_assign_slots(vis, N, slots);
    assert(n4 == 16);
    assert_no_holes(slots, N, 16);
    assert(slots[15] == 15);

    /* Bounds guarantee Sound starts dead centre and no extreme empties the screen. */
    muse_hc_geom_t g;
    muse_hc_geom_init(&g, 466, 466);
    for (int vis_n = 1; vis_n <= MUSE_HC_MAX_SLOTS; vis_n++) {
        muse_hc_bounds_t b;
        muse_hc_compute_bounds(&g, vis_n, &b);
        assert(b.content_w >= g.screen_w);
        assert(b.content_h >= g.screen_h);
        /* Sound (0, 0) starts at screen centre (233, 233). */
        assert(b.origin_x - b.init_scroll_x == g.screen_w / 2);
        assert(b.origin_y - b.init_scroll_y == g.screen_h / 2);

        /* At every scroll extreme (0, max), at least one bubble stays visible inside screen. */
        int extremes[4][2] = {
            { 0, 0 },
            { b.max_scroll_x, 0 },
            { 0, b.max_scroll_y },
            { b.max_scroll_x, b.max_scroll_y },
        };
        int half_b = g.bubble_px / 2;
        for (int e = 0; e < 4; e++) {
            int sx = extremes[e][0], sy = extremes[e][1];
            bool any_visible = false;
            for (int i = 0; i < vis_n; i++) {
                int cx, cy;
                muse_hc_slot_pos(&g, i, &cx, &cy);
                int scr_x = b.origin_x + cx - sx;
                int scr_y = b.origin_y + cy - sy;
                if (scr_x + half_b > 0 && scr_x - half_b < g.screen_w &&
                    scr_y + half_b > 0 && scr_y - half_b < g.screen_h) {
                    any_visible = true;
                    break;
                }
            }
            assert(any_visible);
        }
    }
    return 0;
}
""")

    def test_round_gating_edge_swipe_and_tap_suppression(self):
        self._run_c(r"""
int main(void) {
    /* Round-only gating. */
    assert(muse_hc_enabled_for_board(true));
    assert(!muse_hc_enabled_for_board(false));

    /* Edge-swipe gate: outer 28 px at 466, scaled with 16 px minimum. */
    assert(muse_hc_is_edge_touch(0, 466));
    assert(muse_hc_is_edge_touch(14, 466));
    assert(muse_hc_is_edge_touch(28, 466));
    assert(!muse_hc_is_edge_touch(29, 466));
    assert(!muse_hc_is_edge_touch(233, 466));
    assert(!muse_hc_is_edge_touch(-1, 466));

    assert(muse_hc_is_edge_touch(22, 360));
    assert(!muse_hc_is_edge_touch(23, 360));

    assert(muse_hc_is_edge_touch(16, 240));
    assert(!muse_hc_is_edge_touch(17, 240));

    /* Tap vs drag suppression. */
    assert(muse_hc_tap_allowed(100, 100, 100, 100, false));
    assert(muse_hc_tap_allowed(100, 100, 110, 90, false));   /* exactly at threshold */
    assert(!muse_hc_tap_allowed(100, 100, 111, 100, false));  /* dragged X */
    assert(!muse_hc_tap_allowed(100, 100, 100, 89, false));  /* dragged Y */
    assert(!muse_hc_tap_allowed(100, 100, 100, 100, true));  /* canvas scrolled */
    assert(!muse_hc_tap_allowed(100, 100, 102, 101, true));  /* scroll even with small delta */
    return 0;
}
""")

    def test_colors_config_and_wiring(self):
        hc = HC_HEADER.read_text()
        expected_colors = {
            "SOUND": "0x7c3aed",
            "DISPLAY": "0xf59e0b",
            "WATCH_FACE": "0xdb2777",
            "BATTERY": "0x22c55e",
            "WIFI": "0x06b6d4",
            "BLUETOOTH": "0x2563eb",
            "TALK": "0x14b8a6",
            "APPEARANCE": "0x0ea5e9",
            "AVATAR": "0xec4899",
            "PASSCODE": "0x64748b",
            "MUSE": "0x8b5cf6",
            "ABOUT": "0x475569",
            "POWER": "0xef4444",
            "RESTART": "0xf97316",
            "DEVELOPER": "0x334155",
        }
        for key, hexval in expected_colors.items():
            self.assertIn(f"#define MUSE_HC_COLOR_{key}", hc)
            self.assertIn(hexval, hc)

        pam_cfg = (ROOT / "devices/sdkconfig.pam-puck").read_text()
        self.assertIn("CONFIG_LV_FONT_MONTSERRAT_12=y", pam_cfg)
        self.assertIn("CONFIG_MUSE_HONEYCOMB_ICONS=y", pam_cfg)
        muse_cfg = (ROOT / "devices/sdkconfig.muse").read_text()
        self.assertNotIn("CONFIG_LV_FONT_MONTSERRAT_12=y", muse_cfg)

        settings_ui = (ROOT / "components/muse/muse_settings_ui.c").read_text()
        self.assertIn("if (muse_hc_enabled_for_board(muse_board->round))", settings_ui)
        self.assertIn("LV_OBJ_FLAG_SCROLL_CHAIN_HOR | LV_OBJ_FLAG_SCROLL_CHAIN_VER", settings_ui)
        self.assertIn("LV_DIR_ALL", settings_ui)
        self.assertIn("lv_obj_set_style_text_opa(sub, 217, 0);", settings_ui)
        self.assertIn("on_power_row", settings_ui)
        self.assertIn("on_restart_row", settings_ui)
        self.assertIn("hc_reflow();", settings_ui)
        self.assertIn("bool muse_settings_ui_edge_swipe_only(void)", settings_ui)
        self.assertIn("void muse_settings_ui_set_canvas_scroll(bool enabled)", settings_ui)
        # Honeycomb home has no "Settings" title header (list path keeps page(tile, "Settings", ...)).
        hc_fn = settings_ui[
            settings_ui.index("static void build_home_honeycomb("):settings_ui.index("static void build_home(")
        ]
        self.assertNotIn('"Settings"', hc_fn)

        muse_ui = (ROOT / "components/muse/muse_ui.c").read_text()
        self.assertIn("muse_settings_ui_edge_swipe_only()", muse_ui)
        self.assertIn("muse_hc_is_edge_touch(p.x, s_h)", muse_ui)
        self.assertIn("muse_settings_ui_set_canvas_scroll(!s_edge_swipe_armed);", muse_ui)

        gen_hdr = (ROOT / "components/muse/muse_icons_honeycomb_gen.h").read_text()
        self.assertIn("gen_ui_assets.py --honeycomb-icons", gen_hdr)
        masks = re.findall(r"static const uint8_t muse_hc_icon_([a-z0-9_]+)_54\[54 \* 54\]", gen_hdr)
        for icon in (
            "volume_up", "display", "battery", "wifi", "bluetooth", "mic", "lock",
            "home", "info", "power", "refresh", "developer", "palette", "avatar",
            "call", "chat", "apps", "videocam",
        ):
            self.assertIn(icon, masks)


if __name__ == "__main__":
    unittest.main()
