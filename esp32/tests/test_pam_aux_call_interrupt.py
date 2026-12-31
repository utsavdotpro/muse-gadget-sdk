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

"""1.75C: BOOT (aux) short tap interrupts Pam; PWR (talk) ends the call."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse"


class PamAuxCallInterrupt(unittest.TestCase):
    def test_175c_button_gpio_mapping(self):
        board = (MUSE / "boards/board_waveshare_s3_175c.c").read_text()
        self.assertIn("PWR_GPIO GPIO_NUM_3", board)
        self.assertIn("muse_gpio_button_init(&s_boot, GPIO_NUM_0)", board)
        self.assertIn("<< 2", board)
        inp = (MUSE / "muse_input.c").read_text()
        self.assertIn("muse_aux_button_logic.h", inp)
        self.assertIn("muse_voice_call_barge_in()", inp)


if __name__ == "__main__":
    unittest.main()