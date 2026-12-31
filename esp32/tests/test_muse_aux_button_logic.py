# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_sanitizers import sanitizer_flags  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LOGIC_H = ROOT / "components/muse/muse_aux_button_logic.h"

HARNESS = r'''
#include <assert.h>
#include <string.h>
#include "muse_aux_button_logic.h"

static muse_aux_btn_state_t s;

int main(void) {
    bool sleep_now = false;
    muse_aux_press_actions_t p;
    muse_aux_release_actions_t r;

    /* Outside call: short press schedules sleep. */
    muse_aux_btn_press(&s, false, false, false, &p);
    assert(!p.wake && !p.toggle_phone_setup);
    muse_aux_btn_release(&s, false, false, &r);
    muse_aux_btn_release_apply(&s, &r);
    assert(r.schedule_sleep && s.sleep_in == MUSE_AUX_DOUBLE_TICKS);

    /* Speaking in call: tap interrupts, no sleep timer. */
    memset(&s, 0, sizeof(s));
    muse_aux_btn_press(&s, true, false, false, &p);
    assert(s.call_interrupt_armed && s.sleep_in == 0);
    muse_aux_btn_release(&s, true, true, &r);
    assert(r.call_barge_in && !r.schedule_sleep);
    muse_aux_btn_release_apply(&s, &r);
    assert(s.sleep_in == 0);

    /* Listening in call: release is no-op (no barge, no sleep). */
    memset(&s, 0, sizeof(s));
    muse_aux_btn_press(&s, true, false, false, &p);
    muse_aux_btn_release(&s, true, false, &r);
    assert(!r.call_barge_in && !r.schedule_sleep);

    /* Call ends before release: armed release must not sleep. */
    memset(&s, 0, sizeof(s));
    muse_aux_btn_press(&s, true, false, false, &p);
    muse_aux_btn_release(&s, false, true, &r);
    assert(!r.schedule_sleep);

    /* Pending sleep_in + in-call press: no phone setup toggle. */
    memset(&s, 0, sizeof(s));
    s.sleep_in = 5;
    muse_aux_btn_press(&s, false, false, false, &p);
    assert(p.toggle_phone_setup);
    memset(&s, 0, sizeof(s));
    s.sleep_in = 5;
    muse_aux_btn_press(&s, true, false, false, &p);
    assert(!p.toggle_phone_setup && s.sleep_in == 0);

    /* In-call press while asleep wakes. */
    memset(&s, 0, sizeof(s));
    muse_aux_btn_press(&s, true, true, false, &p);
    assert(p.wake);

    /* Long hold still powers off. */
    memset(&s, 0, sizeof(s));
    s.swallow = false;
    for (int i = 0; i < MUSE_AUX_LONG_TICKS; i++) {
        muse_aux_btn_hold_tick(&s, true, &p);
    }
    assert(p.power_off);

    /* Outside call: double-press path still arms sleep timer on release. */
    memset(&s, 0, sizeof(s));
    muse_aux_btn_press(&s, false, false, false, &p);
    muse_aux_btn_release(&s, false, false, &r);
    muse_aux_btn_release_apply(&s, &r);
    assert(s.sleep_in == MUSE_AUX_DOUBLE_TICKS);
    for (int i = 0; i < MUSE_AUX_DOUBLE_TICKS; i++) {
        muse_aux_btn_tick_sleep(&s, &sleep_now);
    }
    assert(sleep_now);

    return 0;
}
'''


class MuseAuxButtonLogic(unittest.TestCase):
    def test_state_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = Path(tmp) / "aux.c"
            exe = Path(tmp) / "aux"
            logic = Path(tmp) / "muse_aux_button_logic.h"
            logic.write_text(LOGIC_H.read_text())
            h.write_text(HARNESS)
            subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror",
                            *sanitizer_flags(), "-I", tmp, str(h), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()