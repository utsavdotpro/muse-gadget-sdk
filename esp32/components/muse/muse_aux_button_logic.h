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

#include <stdbool.h>
#include <stdint.h>

/* Matches muse_input.c aux_button: HINT_TICKS / LONG_TICKS / DOUBLE_TICKS. */
#ifndef MUSE_AUX_HINT_TICKS
#define MUSE_AUX_HINT_TICKS 60
#endif
#ifndef MUSE_AUX_LONG_TICKS
#define MUSE_AUX_LONG_TICKS 150
#endif
#ifndef MUSE_AUX_DOUBLE_TICKS
#define MUSE_AUX_DOUBLE_TICKS 25
#endif

typedef struct {
    int held;
    bool swallow;
    bool hinted;
    int sleep_in;
    bool call_interrupt_armed;
} muse_aux_btn_state_t;

typedef struct {
    bool wake;
    bool clear_sleep_in;
    bool arm_call_interrupt;
    bool toggle_phone_setup;
    bool call_barge_in;
    bool schedule_sleep;
    bool power_off_hint;
    bool power_off;
    bool restore_caption;
    bool consume_release;
} muse_aux_press_actions_t;

typedef struct {
    bool call_barge_in;
    bool schedule_sleep;
    bool restore_caption;
    bool disarm_call_interrupt;
} muse_aux_release_actions_t;

static inline void muse_aux_btn_tick_sleep(muse_aux_btn_state_t *s, bool *sleep_now)
{
    *sleep_now = false;
    if (s->sleep_in > 0 && --s->sleep_in == 0) {
        *sleep_now = true;
    }
}

static inline void muse_aux_btn_press(muse_aux_btn_state_t *s, bool in_call, bool asleep,
                                      bool passcode_locked, muse_aux_press_actions_t *out)
{
    *out = (muse_aux_press_actions_t){0};
    s->held = 0;
    s->hinted = false;
    if (in_call) {
        out->clear_sleep_in = true;
        out->arm_call_interrupt = true;
        s->call_interrupt_armed = true;
        out->wake = asleep;
        s->swallow = false;
        s->sleep_in = 0;
        return;
    }
    s->swallow = asleep;
    if (s->swallow) {
        out->wake = true;
        return;
    }
    if (s->sleep_in) {
        s->sleep_in = 0;
        s->swallow = true;
        if (!passcode_locked) {
            out->toggle_phone_setup = true;
        }
    }
}

static inline void muse_aux_btn_hold_tick(muse_aux_btn_state_t *s, bool power_off_capable,
                                          muse_aux_press_actions_t *out)
{
    *out = (muse_aux_press_actions_t){0};
    if (s->swallow || !power_off_capable) {
        return;
    }
    s->held++;
    if (s->held == MUSE_AUX_HINT_TICKS) {
        out->power_off_hint = true;
        s->hinted = true;
    } else if (s->held == MUSE_AUX_LONG_TICKS) {
        s->swallow = true;
        out->power_off = true;
    }
}

static inline void muse_aux_btn_release(muse_aux_btn_state_t *s, bool in_call, bool speaking_view,
                                        muse_aux_release_actions_t *out)
{
    *out = (muse_aux_release_actions_t){0};
    if (s->swallow) {
        out->disarm_call_interrupt = true;
        s->call_interrupt_armed = false;
        return;
    }
    if (s->hinted) {
        out->restore_caption = true;
        out->disarm_call_interrupt = true;
        s->call_interrupt_armed = false;
        return;
    }
    if (s->call_interrupt_armed) {
        out->disarm_call_interrupt = true;
        s->call_interrupt_armed = false;
        if (in_call && speaking_view && s->held < MUSE_AUX_LONG_TICKS) {
            out->call_barge_in = true;
        }
        return;
    }
    if (!in_call) {
        out->schedule_sleep = true;
    }
    out->disarm_call_interrupt = true;
    s->call_interrupt_armed = false;
}

/* Apply release side effects to state after actions are handled. */
static inline void muse_aux_btn_release_apply(muse_aux_btn_state_t *s, const muse_aux_release_actions_t *out)
{
    if (out->schedule_sleep) {
        s->sleep_in = MUSE_AUX_DOUBLE_TICKS;
    }
    (void)out;
}