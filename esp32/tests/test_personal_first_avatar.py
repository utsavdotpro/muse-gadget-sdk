# Copyright (c) Meta Platforms, Inc. and affiliates.
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Personal-first avatar: canvas stays visible unless face bg is up; decoder
falls back to Pixel Muse when no personal frame is available."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUSE_UI = ROOT / 'components/muse/muse_ui.c'


class PersonalFirstAvatar(unittest.TestCase):
    def test_face_bg_hides_canvas_only_when_up(self):
        text = MUSE_UI.read_text()
        body = text[text.index('static void face_bg_visibility(void)'):]
        body = body[: body.index('static float s_level')]
        self.assertIn('lv_obj_set_flag(s_canvas, LV_OBJ_FLAG_HIDDEN, up);', body)
        self.assertNotIn('s_avatar_visible', body)

    def test_decoder_falls_back_to_pixel_muse(self):
        text = MUSE_UI.read_text()
        open_dec = text.index('static lv_result_t muse_dec_open(')
        close = text.index('static void muse_dec_close', open_dec)
        block = text[open_dec:close]
        self.assertRegex(
            block,
            r'if \(!personal\) \{\s*muse_pixel_scale\(',
            msg='missing pixel fallback when personal blit unavailable',
        )
        self.assertNotRegex(
            block,
            r'muse_avatar_source\(\) == MUSE_AVATAR_PERSONAL.*memset\(buf->data',
        )


if __name__ == '__main__':
    unittest.main()