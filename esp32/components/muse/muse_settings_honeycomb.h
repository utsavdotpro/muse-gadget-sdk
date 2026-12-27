/*
 * Copyright (c) Meta Platforms, Inc. and affiliates.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#pragma once

/*
 * Equal-bubble honeycomb geometry, centre-out slot order, edge-swipe gate,
 * and tap-vs-drag suppression for the round-screen Settings home (mock v4).
 *
 * Plain C with no LVGL or ESP-IDF dependency so host tests compile and verify
 * it directly.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MUSE_HC_REF_H         466
#define MUSE_HC_BUBBLE_REF    119
#define MUSE_HC_PITCH_X_REF   140
#define MUSE_HC_PITCH_Y_REF   122
#define MUSE_HC_ICON_REF       54
#define MUSE_HC_EDGE_REF       28
#define MUSE_HC_EDGE_MIN       16
#define MUSE_HC_DRAG_THRESH    10

/* Bubble fill colours (mock v4 palette + harmonious extras). */
#define MUSE_HC_COLOR_SOUND        0x7c3aed
#define MUSE_HC_COLOR_DISPLAY      0xf59e0b
#define MUSE_HC_COLOR_WATCH_FACE   0xdb2777
#define MUSE_HC_COLOR_BATTERY      0x22c55e
#define MUSE_HC_COLOR_WIFI         0x06b6d4
#define MUSE_HC_COLOR_BLUETOOTH    0x2563eb
#define MUSE_HC_COLOR_TALK         0x14b8a6
#define MUSE_HC_COLOR_APPEARANCE   0x0ea5e9
#define MUSE_HC_COLOR_AVATAR       0xec4899
#define MUSE_HC_COLOR_PASSCODE     0x64748b
#define MUSE_HC_COLOR_MUSE         0x8b5cf6
#define MUSE_HC_COLOR_ABOUT        0x475569
#define MUSE_HC_COLOR_POWER        0xef4444
#define MUSE_HC_COLOR_RESTART      0xf97316
#define MUSE_HC_COLOR_DEVELOPER    0x334155
/* Harmonious extras for conditional home items outside the 15-bubble mock. */
#define MUSE_HC_COLOR_LIVE_CALL    0x10b981
#define MUSE_HC_COLOR_CHAT         0x6366f1
#define MUSE_HC_COLOR_RUN_APPS     0x0d9488
#define MUSE_HC_COLOR_APPS         0x0891b2
#define MUSE_HC_COLOR_CAMERA       0xe11d48
#define MUSE_HC_COLOR_WEATHER      0x0284c7
#define MUSE_HC_COLOR_WEATHERXM    0x7e22ce

typedef struct {
    int8_t q;
    int8_t r;
} muse_hc_slot_t;

/*
 * Centre-out axial coordinates: x = pitch_x * (q + r/2), y = pitch_y * r.
 *
 *   Ring 0 (index 0):     centre (Sound)
 *   Ring 1 (indices 1-6): 6 immediate neighbours (~140 px radius)
 *   Ring 2 (indices 7-12): 6 inner edge midpoints (~243 px radius, peeking)
 *   Ring 2 (indices 13-18): 6 outer corners (~280 px radius, revealed on pan)
 *   Ring 3 (indices 19-26): outer overflow slots for configs with >19 items
 */
static const muse_hc_slot_t MUSE_HC_SLOTS[] = {
    /* Ring 0 */
    {  0,  0 },
    /* Ring 1 (clockwise from top-left) */
    {  0, -1 },
    {  1, -1 },
    {  1,  0 },
    {  0,  1 },
    { -1,  1 },
    { -1,  0 },
    /* Ring 2 inner (edge midpoints, dist ~243 px at 466) */
    {  1, -2 },
    {  2, -1 },
    {  1,  1 },
    { -1,  2 },
    { -2,  1 },
    { -1, -1 },
    /* Ring 2 outer (corners, dist ~280 px at 466) */
    {  0, -2 },
    {  2, -2 },
    {  2,  0 },
    {  0,  2 },
    { -2,  2 },
    { -2,  0 },
    /* Ring 3 overflow */
    {  2, -3 },
    {  3, -2 },
    {  3, -1 },
    {  2,  1 },
    { -2,  3 },
    { -3,  2 },
    { -3,  1 },
    { -2, -1 },
};

#define MUSE_HC_MAX_SLOTS ((int)(sizeof(MUSE_HC_SLOTS) / sizeof(MUSE_HC_SLOTS[0])))

typedef struct {
    int screen_w;
    int screen_h;
    int bubble_px;
    int pitch_x;
    int pitch_y;
    int icon_px;
    int edge_swipe_px;
} muse_hc_geom_t;

typedef struct {
    int x; /* bubble centre relative to cluster centre (0, 0) */
    int y;
} muse_hc_point_t;

typedef struct {
    int content_w;
    int content_h;
    int origin_x;       /* cluster centre (0, 0) in canvas coordinates */
    int origin_y;
    int init_scroll_x;  /* scroll offset that places (origin_x, origin_y) at screen centre */
    int init_scroll_y;
    int max_scroll_x;
    int max_scroll_y;
} muse_hc_bounds_t;

static inline int muse_hc_scale(int ref_px, int screen_h)
{
    if (screen_h <= 0) {
        return ref_px;
    }
    return (int)(((int64_t)ref_px * screen_h + MUSE_HC_REF_H / 2) / MUSE_HC_REF_H);
}

static inline int muse_hc_edge_swipe_px(int screen_h)
{
    int px = muse_hc_scale(MUSE_HC_EDGE_REF, screen_h);
    return px < MUSE_HC_EDGE_MIN ? MUSE_HC_EDGE_MIN : px;
}

static inline bool muse_hc_is_edge_touch(int x, int screen_h)
{
    return x >= 0 && x <= muse_hc_edge_swipe_px(screen_h);
}

static inline void muse_hc_geom_init(muse_hc_geom_t *g, int screen_w, int screen_h)
{
    g->screen_w = screen_w;
    g->screen_h = screen_h;
    g->bubble_px = muse_hc_scale(MUSE_HC_BUBBLE_REF, screen_h);
    g->pitch_x = muse_hc_scale(MUSE_HC_PITCH_X_REF, screen_h);
    g->pitch_y = muse_hc_scale(MUSE_HC_PITCH_Y_REF, screen_h);
    g->icon_px = muse_hc_scale(MUSE_HC_ICON_REF, screen_h);
    g->edge_swipe_px = muse_hc_edge_swipe_px(screen_h);
}

/* Honeycomb home runs on round panels only; non-round boards keep the list. */
static inline bool muse_hc_enabled_for_board(bool round)
{
    return round;
}

/* Slot index -> centre (x, y) relative to (0, 0). Symmetric about origin. */
static inline void muse_hc_slot_pos(const muse_hc_geom_t *g, int slot_index, int *x, int *y)
{
    if (slot_index < 0 || slot_index >= MUSE_HC_MAX_SLOTS) {
        *x = 0;
        *y = 0;
        return;
    }
    int q = MUSE_HC_SLOTS[slot_index].q;
    int r = MUSE_HC_SLOTS[slot_index].r;
    int twice = 2 * q + r;
    *x = (g->pitch_x * twice) / 2;
    *y = g->pitch_y * r;
}

/*
 * Pack visible items into contiguous centre-out slots with no holes.
 * `visible[i]` is true when item i should appear; `slot_out[i]` receives its
 * assigned slot index (or -1 when hidden). Returns the number of visible items.
 */
static inline int muse_hc_assign_slots(const bool *visible, int count, int *slot_out)
{
    int next = 0;
    for (int i = 0; i < count; i++) {
        if (visible[i] && next < MUSE_HC_MAX_SLOTS) {
            slot_out[i] = next++;
        } else {
            slot_out[i] = -1;
        }
    }
    return next;
}

/*
 * Compute canvas dimensions and initial scroll offset so that:
 *   - cluster centre (0, 0) starts dead centre on screen;
 *   - the outermost bubble centre can be panned to screen centre, so at least
 *     one bubble always stays on screen at every scroll limit.
 */
static inline void muse_hc_compute_bounds(const muse_hc_geom_t *g, int visible_count,
                                          muse_hc_bounds_t *b)
{
    int half_b = g->bubble_px / 2;
    int min_x = -half_b, max_x = half_b;
    int min_y = -half_b, max_y = half_b;
    for (int i = 0; i < visible_count && i < MUSE_HC_MAX_SLOTS; i++) {
        int cx, cy;
        muse_hc_slot_pos(g, i, &cx, &cy);
        if (cx - half_b < min_x) min_x = cx - half_b;
        if (cx + half_b > max_x) max_x = cx + half_b;
        if (cy - half_b < min_y) min_y = cy - half_b;
        if (cy + half_b > max_y) max_y = cy + half_b;
    }

    int margin_x = g->screen_w > g->bubble_px ? (g->screen_w / 2) - half_b : 0;
    int margin_y = g->screen_h > g->bubble_px ? (g->screen_h / 2) - half_b : 0;

    b->origin_x = -min_x + margin_x;
    b->origin_y = -min_y + margin_y;
    b->content_w = (max_x - min_x) + 2 * margin_x;
    b->content_h = (max_y - min_y) + 2 * margin_y;
    if (b->content_w < g->screen_w) {
        b->origin_x += (g->screen_w - b->content_w) / 2;
        b->content_w = g->screen_w;
    }
    if (b->content_h < g->screen_h) {
        b->origin_y += (g->screen_h - b->content_h) / 2;
        b->content_h = g->screen_h;
    }

    b->max_scroll_x = b->content_w - g->screen_w;
    b->max_scroll_y = b->content_h - g->screen_h;
    b->init_scroll_x = b->origin_x - g->screen_w / 2;
    b->init_scroll_y = b->origin_y - g->screen_h / 2;
    if (b->init_scroll_x < 0) b->init_scroll_x = 0;
    if (b->init_scroll_x > b->max_scroll_x) b->init_scroll_x = b->max_scroll_x;
    if (b->init_scroll_y < 0) b->init_scroll_y = 0;
    if (b->init_scroll_y > b->max_scroll_y) b->init_scroll_y = b->max_scroll_y;
}

static inline int muse_hc_clamp(int v, int lo, int hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

/*
 * Tap vs drag suppression: reject a bubble click if the canvas started
 * scrolling during the press or the pointer moved past MUSE_HC_DRAG_THRESH
 * pixels on either axis.
 */
static inline bool muse_hc_tap_allowed(int x0, int y0, int x1, int y1, bool scrolled)
{
    if (scrolled) {
        return false;
    }
    int dx = x1 - x0;
    int dy = y1 - y0;
    if (dx < 0) dx = -dx;
    if (dy < 0) dy = -dy;
    return dx <= MUSE_HC_DRAG_THRESH && dy <= MUSE_HC_DRAG_THRESH;
}
