# Instant voice actions: exploration and plan (Wave Charm, pam-puck)

Plan only. This document changes no firmware or config. It is for the engineer
who builds V1. Evidence is `file:line` on `main` at `10afba60` (semver 1.1.0),
and PR #43 (`copilot/wave-charm-replace-prs-41-42`) is read as the likely
future `main`. All paths are relative to `esp32/`.

The ask (Ideas Lab #1, Utsav, 28 Dec 2026): answer simple voice requests on
the puck (currency INR/USD/THB from cached rates, arithmetic such as
`200x19`, brightness such as `10%`) without waiting for Muse's reply. The
goal is lower latency. Offline use is not a goal.

---

## 0. Verdict summary

| Question | Verdict |
|---|---|
| Voice-note mode (hold the top button): does the puck get the transcript before Muse replies? | **No, not on the PSRAM session backend the puck uses.** Speech goes up as audio, the server transcribes it, and the firmware never reads the words it heard. The transcribed text only reaches the device inside the `message.user` row upsert on `/chat/subscribe`, and the session backend reads only that row's id. The request is already with Muse by then, and it can't be recalled. |
| Call mode (short press, hands-free realtime): does the puck get the transcript before Muse replies? | **Yes, as an event, but in a race.** `conversation.item.input_audio_transcription.completed` carries the full user transcript on the session task. The server starts the reply on its own (server VAD), so the reply may already be playing. The device can cut it off locally with `muse_voice_call_barge_in()` (cancels the open response and flushes playback). The cancel is best effort on the server. |
| Can we cancel the Muse request cleanly when we answer locally? | **Voice note: no.** `muse_chat_turn_cancel()` only ends the turn locally. There is no server cancel, Muse still answers, and the reply still lands in the chat. **Call: partly.** `response.cancel` plus a local flush; the user item stays in Muse's conversation. |
| Does on-device matching win latency? | **In calls, yes.** It can show the result as soon as the transcript event arrives, and Muse's spoken reply is cut. **In voice notes, it only wins if the `message.user` transcript row arrives clearly before the first reply text.** Nothing in the repo shows that ordering; it has to be measured (§5, kill criterion K1). |
| Recommended V1 | **Build the pure matcher (new files, host-tested) now.** Integrate into **calls first** (hook in `muse_voice_call.cpp`, not touched by #43). For voice notes, integrate **show-only**: show the local answer as soon as the transcript row arrives, never suppress Muse, and only after the K1 measurement passes. |

---

## 1. Transcript timing (make-or-break)

### 1a. Voice-note mode (the default turn: hold the top button)

Evidence chain:

1. **The dictation path is compiled out.** `components/muse/muse_chat_session.cpp:188-193`:
   *"The VM's streaming dictation has no ASR behind it right now, so each press
   goes to the chat as a voice note ... and the server transcribes it."*
   `#define VOICE_NOTE 1`. `turn_begin()` (`muse_chat_session.cpp:1862-1878`)
   opens the note on `/chat/stream` (`open_note`, `:1973`, `:1989`) and returns
   before the `/api/voice/dictation` branch (`:1884`).
2. **In dictation mode the transcript would arrive first, but that mode is off.** The only place
   where the firmware holds the user's words before posting the chat is
   `post_chat()` (`muse_chat_session.cpp:2190-2207`). It is called from
   `on_dictation_line()` (`:2308`) on the final transcript (`:2331`, `:2378`) and sends the
   text to the chat with `send_chat(text, ...)`. With `VOICE_NOTE 1` it is never
   reached for a talk turn.
3. **Voice notes upload audio only.** `docs/pam-puck.md:9-11`: notes
   *"request `output_modality: text` and use base64-encoded PCM WAV"*.
   On `main` the audio streams while recording (`components/muse/muse_voice.c:1738`,
   `:1873-1874` `go_live()`). **PR #43 changes this:** Opus notes never stream.
   `finish_note()` sends the whole note in one request after the release (#43 diff,
   `muse_voice.c` hunk `@@ -3086`, `feed_rest_opus(...)`), and `MAX_SECS` becomes 30.
   After #43, no text can exist anywhere until the entire note has uploaded.
4. **The server's transcript comes back only as the user row.** The session
   backend's `on_event()` (`muse_chat_session.cpp:3548-3562`) handles
   `message.user` and keeps **only its id** (`s_turn.user_row`). It never reads
   the row's text. The Link backend (used without PSRAM, not the puck) shows what
   that row holds: `components/muse/muse_chat_link.c:1222-1233`,
   *"The row reads `<transcript>\n[file:audio/wav ...]`, or `[Voice note]`
   before transcription."* The row is an upsert: first the placeholder,
   then the transcript. The test fixture `tests/test_muse_chat_link_errors.py:350`
   uses `"display_text":"Hello\n[file:audio/wav note]"`. That is a handwritten
   fixture, not a capture.
5. **Cancelling is local only.** `CMD_CANCEL` → `turn_finish()`
   (`muse_chat_session.cpp:5092-5096`). No cancel or stop endpoint exists. The only
   endpoints are `/chat/stream`, `/chat/subscribe`, `/api/voice/dictation`,
   and `/api/gadget/control` (`:1420`, `:1884`, `:1989`, `:2173`, `:4634`). By the time the
   transcript row arrives, the ack has arrived (`on_chat_ack`, `EV_SENT`,
   `:3765`, `:3793`) and Muse owns the request. A reply that finishes after the
   turn ended is still stored in Latest Reply (`:3537`).

**Verdict (voice note):** the transcript reaches the device (if the firmware
starts reading it) **after the full upload and server STT, with or before
Muse's reply, in an order nothing in the repo guarantees**. The firmware can
act on it before the reply only if the row arrives first. It **cannot
cancel Muse's request cleanly**. V1 design for notes: **show first,
never suppress.** Show the local answer as soon as the `message.user`
transcript row arrives, and let Muse's reply follow as today (it goes
to Latest Reply as usual). The latency win is then
`t(first reply text) − t(transcript row)` per note. It must be measured
(§5) before the voice-note part ships (K1).

A larger, **not-V1** option wins outright: flip a note to the dictation path
(`VOICE_NOTE 0`), so `post_chat()` has the text before anything goes to the
chat and a local answer can skip `send_chat()` entirely. It is blocked by
`:188-191` ("no ASR behind it right now") and would bypass the Opus offline
notes. Revisit only if a live probe of `/api/voice/dictation` returns
`final` lines (`tests/test_muse_dictation.py` tests the firmware side only).

### 1b. Call mode (short press: hands-free realtime call)

- The puck's calls are hands-free. `muse_voice_ptt_enabled()` returns false
  outside the StopWatch family (`components/muse/muse_voice.c:561-568`), and
  `docs/pam-puck.md:4-6` says a short press starts or ends a call.
- The user transcript arrives as
  `conversation.item.input_audio_transcription.completed` →
  `MUSE_VC_EV_USER_TEXT` (`components/muse/muse_voice_call_core.c:686-689`;
  parsed in `tests/test_muse_voice_call.py:249`).
- On the **session task** it is decoded, then cut to the caption tail:
  `components/muse/muse_voice_call.cpp:1263-1268`,
  `muse_chat_tail_words(decode_caption(ev.text), heard, ...)` →
  `emit(MUSE_VOICE_CALL_EV_HEARD, heard)`. The voice task only gets the **tail**,
  and shows it as a caption (`muse_voice.c:3514-3517`). **The full text exists
  only at `muse_voice_call.cpp:1265`**, before `muse_chat_tail_words`.
- The reply is started by the server (`input_audio_buffer.speech_stopped`,
  `response.created`; `muse_voice_call_core.c:644-650`). The repo does not
  document ordering between the transcription event and `response.created`
  or the first reply audio. Typically (OpenAI-style realtime) transcription is
  asynchronous and can land before or after the reply starts. **Measure it (§5).**
- **Cancel exists:** `muse_voice_call_barge_in()` (`muse_voice_call.h:84-89`) works from
  any task in a hands-free call. It cancels the open response and flushes
  playback, and no reply audio or words play until a new response starts.
  The server side is best effort (`muse_voice_call.cpp:250-253`):
  `response.cancel` *"stops the agent work bound to that response, if any"*.

**Verdict (call):** the firmware **can** act on the transcript before Muse
finishes replying, and can cut Muse's reply locally. Muse's conversation
keeps the user's utterance, and a very short spoken reply may already have
started. This is the primary V1 target.

---

## 2. Hook points, fall-through, locked PIN

### Matcher contract (both modes)

```c
/* components/muse/muse_instant.h (new) */
typedef enum { MUSE_INSTANT_NONE = 0, MUSE_INSTANT_CALC, MUSE_INSTANT_FX, MUSE_INSTANT_BRIGHT } muse_instant_kind_t;
typedef struct {
    muse_instant_kind_t kind;
    double a;                 /* CALC: left operand; FX: amount; BRIGHT: value */
    double b;                 /* CALC: right operand */
    char op;                  /* CALC: + - * /   BRIGHT: '=' absolute, '+'/'-' relative */
    muse_curr_code_t from, to;/* FX */
} muse_instant_t;
/* Pure, allocation-free, any thread. True only on a strict whole-utterance match. */
bool muse_instant_match(const char *utterance, muse_instant_t *out);
/* Pure: formats the on-screen line, e.g. "200 × 19 = 3,800". False on any eval error. */
bool muse_instant_format(const muse_instant_t *m, const muse_curr_rates_t *rates, int64_t now_epoch,
                         char *out, size_t cap);
```

**Fall-through has to stay byte-for-byte identical:** every hook is
`if (CONFIG_MUSE_INSTANT_ACTIONS && !muse_passcode_locked() && muse_instant_match(text, &m) && muse_instant_format(...)) { ...act... }`
placed **before** the existing code, with no `else`. If anything returns false
(no match, parse error, missing rates, divide by zero, lock), the existing
statements run unchanged. Under `#if CONFIG_MUSE_INSTANT_ACTIONS` the whole
hook compiles out. A host test greps the hook to check this (§6).

### Call mode hook (primary)

- **Where:** `components/muse/muse_voice_call.cpp:1263`, `case MUSE_VC_EV_USER_TEXT:`,
  inside `if (before)`, on the **decoded full text** (`decode_caption(ev.text)`),
  before `muse_chat_tail_words`.
- **Action on match:** `muse_voice_call_barge_in()` (cuts Muse's reply), then
  hand the formatted line to the voice task, which shows it. Showing needs
  the voice task because `muse_voice.c:3514` owns the call caption. V1 option
  that doesn't touch `muse_voice.c`: emit `MUSE_VOICE_CALL_EV_HEARD` with the
  **result line** in place of the heard tail (for example `= 3,800  (200 × 19)`).
  The existing `muse_voice.c:3514-3517` handler then shows it as the caption
  with no change in `muse_voice.c`. It is wrapped in quotes (`"\"%s\""`),
  which is acceptable for V1; a dedicated event is a post-#43 polish.
- **Brightness:** `muse_settings_set_brightness()` from the session task.
  Calling it from a non-UI task has precedent: BLE calls it,
  `components/muse/muse_ble.c:346-347`.

### Voice-note hook (secondary, after K1)

- **Where (reading the transcript):** `components/muse/muse_chat_session.cpp:3548-3562`,
  `on_event()`'s `message.user` branch, only when
  `s_turn.phase != P_IDLE` and the row id is this turn's. Read `display_text`,
  cut at `"\n[file:"`, and skip `"[Voice note]"`, as `muse_chat_link.c:1222-1233`
  does. Add `mark(M_HEARD)` (new mark, `:583-584`) so the existing
  `timing (ms after release)` log (`:615-626`) shows it.
- **Action:** emit `MUSE_CHAT_EV_HEARD` with the result line. `chat_reply()`
  already shows it as the caption until the reply starts
  (`muse_voice.c:2026-2029`, `if (!speaking && !replied)`). **No suppression**
  and no `muse_chat_turn_cancel()`: Muse's reply replaces the caption as today.
  This is the smallest change and touches no #43 file. Keeping the local answer
  on screen after Muse's reply arrives needs `muse_voice.c` (post-#43 step).

### Locked PIN

- While locked, no turn or call can start. A talk press opens the keypad
  (`muse_input.c:1129-1140`), and a call asks to unlock (`ask_call`, `muse_input.c:4120-4127`).
  Session-side silent turns check `!muse_passcode_locked()`
  (`muse_chat_session.cpp:5115`).
- The lock doesn't engage during a call or own turn (`muse_ui.c:4266-4272`,
  `passcode_busy`). The hooks still check `!muse_passcode_locked()` at match
  time, in case that ever changes. **Rule: no instant action, display or
  brightness change while locked.**

---

## 3. Reuse inventory

| Need | Symbol | File:line | Reuse |
|---|---|---|---|
| Arithmetic evaluation | `bool muse_calc_eval_expr(const char *expr, double *out)` | `components/muse/muse_pam_apps_core.h:195`, impl `muse_pam_apps_core.c:310` | **As is.** Pure C with no LVGL. Accepts `+ - * x /`, parentheses and decimals. Divide by zero returns false. Max 63 chars (`MUSE_CALC_EXPR_CAP 64`, `core.h:155`). The matcher builds `"200*19"` and calls it. |
| Number formatting | `void muse_calc_format_number(double, char*, size_t)` | `core.h:196`, `core.c:70` | As is (10 significant digits, `MUSE_CALC_SIG_DIGITS`). |
| Currency codes | `muse_curr_code_t` `MUSE_CURR_THB/INR/USD` | `core.h:210-214` | As is. |
| Rates struct | `muse_curr_rates_t {inr_per_thb_e6, usd_per_thb_e6, date, fetched_epoch, valid}` | `core.h:232-238` | As is. |
| Pair rate (THB pivot) | `bool muse_curr_pair_rate(const muse_curr_rates_t*, from, to, double*)` | `core.h:301-302` | As is. Returns false when rates are invalid. |
| Money format | `muse_curr_format_money`, `muse_curr_converted_decimals` | `core.h:308`, `:311` | As is. |
| Rate age/date text | `muse_curr_format_short_date`, `muse_curr_format_status` | `core.h:335`, `:338-340` | As is. It never invents an age when the clock is unsynced. |
| **Cached rates access** | `static muse_curr_rates_t s_rates` + `static nvs_load_once()` + `s_rate_lock` | `components/muse/muse_pam_apps_ui.c:58`, `:188-224` | **Needs extraction.** Both are `static` in the UI file. Add one accessor in `muse_pam_apps_ui.c` (or move into a new `muse_pam_fx_cache.c`): `bool muse_pam_fx_rates(muse_curr_rates_t *out)` = `nvs_load_once(); lock; *out = s_rates; unlock; return out->valid;`. NVS keys are `pam_apps`/`inr_e6`/`usd_e6`/`date`/`epoch` (`core.h:206`, `ui.c:42-46`). |
| Offline behaviour | — | `ui.c:188-224`, `fx_fetch_task` `:321`, `start_fetch_if_online` `:365-382` | The cache loads once from NVS. A failed fetch keeps the cache, and no cache means `valid=false`. Fetches happen **only when the Currency app opens** (`pam_fx` task). V1 does **not** fetch on a voice action: it uses the cache and falls through to Muse when `!valid`. |
| Brightness get/set | `int muse_settings_brightness(void)`, `void muse_settings_set_brightness(int pct)` | `components/muse/muse_settings.h:119`, `:194`; impl `muse_settings.c:817-822` | **As is.** Takes a percentage, clamps to `BRIGHTNESS_MIN..100` (min 10 by default, `muse_settings.c:88-91`), persists to NVS `"bright"`, and notifies listeners. The UI applies it through `apply_brightness()` → `muse_board->set_brightness` (`muse_ui.c:4253-4259`). The minimum is `muse_settings_brightness_min()` (`:197`). |
| Build gating | `muse_pam_apps_core.c` only built with `CONFIG_MUSE_PAM_BUILTIN_APPS` | `components/muse/CMakeLists.txt:101-102` | The new Kconfig option must `depends on MUSE_PAM_BUILTIN_APPS`. |
| Existing host test | `tests/test_pam_builtin_apps.py` + `tests/pam_builtin_apps_harness.c` | — | Compiles `muse_pam_apps_core.c` alone with `-Werror`. Passes on `main` (2 tests, checked in this session). |

"10%" in the ask: the floor is 10 (`muse_settings.c:91`), so "brightness to 5"
clamps to 10. Show the value that was actually applied (`muse_settings_brightness()` after the set).

---

## 4. V1 design

### Files (all new, no overlap with #43)

- `components/muse/muse_instant.h` / `muse_instant.c`: pure C matcher and
  formatter (above), no ESP-IDF or LVGL includes, host-compilable with
  `muse_pam_apps_core.c`.
- `tests/instant_actions_harness.c` + `tests/test_instant_actions.py`, following
  the `test_pam_builtin_apps.py` pattern.
- Integration (small, later): `Kconfig` option `MUSE_INSTANT_ACTIONS`
  (`depends on MUSE_PAM_BUILTIN_APPS`, default n), a `CMakeLists.txt` source line,
  the accessor in `muse_pam_apps_ui.c`, the hooks in `muse_voice_call.cpp` and
  `muse_chat_session.cpp`, and `CONFIG_MUSE_INSTANT_ACTIONS=y` in `sdkconfig.pam-puck`.
  The Kconfig and sdkconfig edits are **not** in this plan PR and wait for #43 (§8).

### Normalisation (before matching)

Lower-case ASCII. Strip one trailing `.`, `?` or `!`. Collapse whitespace. Drop
thousands commas inside digit runs (`1,000` → `1000`). Map `×`/`*`/`x` between
numbers to `*` and `÷` to `/`. Strip at most one leading politeness or wake
prefix from a closed list: `muse,`, `hey muse,`, `ok`, `please`, and `what's`,
`what is`, `calculate` for CALC only. Anything else left over means **no match**.

### Intent grammar (strict, whole utterance, `NUM` = `-?\d+(\.\d+)?`)

**Arithmetic (CALC):** exactly one binary operation.

- `NUM (times|x|\*|×|multiplied by) NUM`
- `NUM (plus|\+) NUM`, `NUM (minus|-) NUM`
- `NUM (divided by|over|/|÷) NUM`
- Optional prefix `what's|what is|calculate`; optional suffix `equals?|=`.
- Evaluated with `muse_calc_eval_expr("A*B")`. The result line is `200 × 19 = 3,800`.

**Currency (FX):** `CUR` is a closed alias table.
- THB: `baht`, `bhat`, `thb`, `thai baht`
- INR: `rupee(s)`, `inr`, `indian rupee(s)`, `rs`
- USD: `dollar(s)`, `usd`, `us dollar(s)`, `bucks`, `$NUM`

Patterns:
- `NUM CUR (in|to|into) CUR`
- `convert NUM CUR (to|into) CUR`
- `how much is NUM CUR in CUR`

`from == to` → no match. `!rates.valid` → no match (Muse answers). The result
line is `500 THB = 1,370 INR`, with a second line from
`muse_curr_format_status()` (rate date and age, honest when offline).

**Brightness (BRIGHT):**
- `(set )?(the )?brightness (to )?NUM( ?%| percent)?`
- `(screen )?brightness NUM( ?%| percent)?`
- `(dimmer|make it dimmer|dim the screen|lower brightness)` → −20
- `(brighter|make it brighter|brighten the screen|raise brightness)` → +20

For absolute values, `NUM` must be in `0..100` or there is no match. The value is
clamped to the minimum by the setter. The result line is `Brightness 50%`.

**Everything else falls through.** That includes a second operator, a trailing
clause, an unknown currency, number words the parser doesn't accept, or an
empty string.

### Number words

**No evidence in the repo shows whether Muse's STT writes `200` or `two hundred`.**
The only user-transcript fixtures are short phrases
(`tests/test_muse_chat_link_errors.py:350`, `:367`;
`tests/test_muse_voice_call.py:249` `'weather'`), none with numbers. V1:
- Accept digits (with decimals and thousands commas) **always**.
- Accept spoken number words **0–999,999** (`zero`…`nineteen`, tens,
  `hundred`, `thousand`, `and`, `point` + digit words) in a bounded parser
  (about 120 lines). The match stays strict: a number word the parser
  doesn't know fails the whole match.
- The build PR must log, **once, at debug level, and only in the
  developer build**, the normalised utterance kind (digit or word) and not the
  text, for 10 test phrases. Record what the STT actually emits in the PR
  description. Don't log transcripts at info level (the repo's rule:
  `muse_voice_call.cpp:1280`, "the message can carry what the caller said").

### Result UI

Screen first: the existing caption, one line for the result, plus the rate
status for FX. Nothing spoken in V1: the puck has no TTS for notes
(`docs/pam-puck.md:6-7`), and in calls local speech would fight Muse's
flushed stream. A short `muse_audio_chirp` is allowed only if it already
plays at that point.

### Memory and flash estimate

- Matcher, number words and formatter: about 450–600 lines of C → **about 5–7 KB
  flash** (-Os, Xtensa). The alias tables are `static const`, under 1 KB of rodata.
- RAM: **0 bytes of heap**, about 0.5 KB of stack (a 256 B normalised copy
  and a 96 B result line) on the caller's task. No static state.
- NVS: brightness is one `u8` write per action (the existing key). No new keys.
- The pam-puck image must stay under the slot limit
  (`idf.py ... build` size check, AGENTS.md "Before you hand back work" 1).
  Report the `idf.py size` delta in the build PR. Stop if it exceeds 16 KB.

---

## 5. Latency: target and measurement

**Target:** the result is on screen **≤ 1 s after speech ends**. Note mode
can't meet this while the note is uploaded whole after release (#43): the
upload plus server STT is the floor there, so the note-mode target is
**"earlier than Muse's first reply text by ≥ 1 s median"**.

**Baselines that already exist in the logs:**
- Notes: `timing (ms after release): sent +… ack +… text +… done +…`
  (`muse_chat_session.cpp:615-626`, marks `:583-584`; `M_RELEASE` at `:2098`,
  `M_TEXT` at `:3138`/`:3733`). **Muse's baseline = `text`.**
- Calls: `call %s live after %d ms` (`muse_voice_call.cpp:792`). There is
  no per-turn mark yet.

**What the build adds (log-only, `ESP_LOGI` with no user text):**
1. Notes: a new mark `M_HEARD` (transcript row seen) and `M_LOCAL` (result
   line emitted) in the same `timing` line. Then
   `local − release` is the new latency and `text − release` the old one.
2. Calls: on `SPEECH_STOPPED` store `t0`. Log
   `instant: speech-end→heard +X ms, →local +Y ms, response.created +Z ms, first reply audio +W ms`
   using `esp_timer_get_time()`.
3. On glass: video of 10 runs per intent (phone at 60 fps, count frames
   from the end of speech to the caption). The log lines must agree within
   about 100 ms. Caption-to-glass on the AMOLED is at most one LVGL frame.

**Run:** 10 phrases × 3 intents × 2 modes on pam-puck over home Wi-Fi.
Record medians and p90 in the build PR.

---

## 6. Tests and audit

### Host tests (new `tests/test_instant_actions.py`, pattern of `test_pam_builtin_apps.py`)

Compile `muse_instant.c` + `muse_pam_apps_core.c` + harness with
`tests/host_sanitizers.py` flags.

**Must match** (with expected line):
`200 times 19`, `200 x 19`, `200 × 19`, `What's 200 times 19?`,
`12.5 plus 7.25`, `1,000 minus 1`, `10 divided by 4`, `two hundred times nineteen`,
`500 baht in rupees`, `100 dollars to baht`, `convert 1000 INR to USD`,
`how much is 50 USD in THB`, `brightness 10 percent`, `set brightness to 50`,
`Set the brightness to 50%.`, `dimmer`, `brighter`.

**Must fall through to Muse** (match returns false):
- `what's 200 times 19 and remind me tomorrow` (a trailing clause)
- `200 times 19 times 3` (a second operator in V1)
- `divide 10 by 0` and `10 divided by 0` (a format error means fall-through)
- `500 euros in rupees` (unknown currency), `100 yen to baht`
- `500 baht` (no target), `baht to rupees` (no amount)
- `convert 100 dollars to dollars`
- `what's the brightness` and `is it bright outside` (no action)
- `brightness 150`, `brightness minus 5`
- `set a timer for 10 minutes` and `volume to 50` (not V1)
- `what is the weather`, `tell me about 200 people`
- `""`, `"."`, a 1 KB string, and a non-ASCII-only string
- `twenty-something times four` (unknown number word)
- FX with `rates.valid == false` → format returns false

**Source-wiring tests** (grep style, as in `test_pam_ui_rotation.py:45`,
`test_kconfig_and_pam_puck_wiring`):
- Each hook is under `#if CONFIG_MUSE_INSTANT_ACTIONS`, calls
  `muse_passcode_locked()` before `muse_instant_match`, and has no `else` that
  changes the existing path.
- The voice-note hook never calls `muse_chat_turn_cancel`.
- Kconfig `MUSE_INSTANT_ACTIONS` `depends on MUSE_PAM_BUILTIN_APPS`, default `n`.

**Sibling suites to run** (they touch the same files):
`test_pam_builtin_apps`, `test_muse_voice_call`, `test_muse_chat_session`,
`test_muse_dictation`, `test_muse_voice_note`, `test_pam_pin_lock`,
`test_muse_passcode`, `test_pam_action_home`, `test_pam_ui_rotation`,
`test_muse_work_status`, `test_speaking_animation`, `test_avatar_clips`,
`test_muse_latest_reply_fonts`, `test_version`, plus #43's
`test_pam_wave_charm` and `test_call_mode_default_avatar` once rebased.
Before the push, run `tools/verify_commit.sh <commit>` (AGENTS.md "Before you
hand back work").

**pam-puck build check:** the `idf.py -B build-pam-puck ...` command in
`docs/pam-puck.md:52-59`, size check under the slot limit, boot log reaches
`starting`.

### Feature-presence audit (the build PR must tick each, with evidence)

| Feature | Where to check |
|---|---|
| Rotate / buttons on top | `CONFIG_MUSE_PAM_UI_ROTATION=1` (`devices/sdkconfig.pam-puck:30-32`), `tests/test_pam_ui_rotation.py` |
| Plain-black avatar, flush to the bottom | `CONFIG_MUSE_AVATAR_FULL_BLEED=y`, `CANVAS_PX=416`; #43 `test_call_mode_default_avatar.py` |
| PIN lock, manual only | `CONFIG_MUSE_PAM_PIN_LOCK=y`, `tests/test_pam_pin_lock.py` |
| Pull-on-open, silent | `tests/test_muse_work_status.py:334` `test_pull_on_open_debounce_guards_and_edge_trigger`, `CMD_SILENT_STATUS` (`muse_chat_session.cpp:5114-5122`) |
| Speaking clip | `tests/test_speaking_animation.py`, `tests/test_avatar_clips.py` |
| Action home | `CONFIG_MUSE_PAM_ACTION_HOME=y`, `tests/test_pam_action_home.py` |
| Calculator / Currency | `CONFIG_MUSE_PAM_BUILTIN_APPS=y`, `tests/test_pam_builtin_apps.py` |
| Latest replies | `muse_latest_reply.c`, `tests/test_muse_latest_reply_fonts.py` |
| Semver | `version.txt` (`1.1.0`) unchanged by the build PR unless it is a release; `tests/test_version.py` |
| Offline notes | `CONFIG_MUSE_PAM_OFFLINE_NOTES=y`, `tests/test_muse_voice_note.py` |

**sdkconfig key-by-key rule:** the build PR's diff of
`devices/sdkconfig.pam-puck` against the then-current `main` (after #43) must
be **exactly one added line**, `CONFIG_MUSE_INSTANT_ACTIONS=y`. Every other
key must be byte-identical. List each key in the PR with the result
"unchanged". No `sdkconfig` regeneration or reordering, and no edits to other device fragments.

---

## 7. Not V1, risks, kill criteria

**Not V1:** true offline ESP-SR MultiNet or on-device ASR; timers; volume;
new currencies or fetch-on-voice; free-form questions; chained
arithmetic or parentheses by voice; spoken confirmation or TTS; suppressing
Muse's reply in voice-note mode; switching notes to `/api/voice/dictation`.

**Risks:**
- R1: in notes, the transcript row may arrive after or with Muse's first text,
  so there is no gain.
- R2: in calls, Muse may speak the answer before the transcription event. The
  local flush then cuts a reply already under way (jarring). `response.cancel`
  is best effort, so Muse's thread keeps the utterance.
- R3: STT writes number words or odd formats (`200×19`, `₹500`), which lowers the match rate.
- R4: a false positive on a question meant for Muse. The strict whole-utterance
  grammar and the near-miss tests reduce this.
- R5: stale rates are presented as current. This is mitigated by always showing the
  `muse_curr_format_status` date and age line.
- R6: merge conflicts with #43 in `muse_voice.c` and `Kconfig` (§8).

**Kill criteria (Pam stops the build):**
- **K1:** after the M_HEARD logging, median `text − heard` over 10 notes is **< 1000 ms**
  (or the row arrives after the text in ≥ 3/10) → drop the voice-note
  integration. Keep calls only.
- **K2:** in calls, median `first reply audio − heard` is **< 0**, with Muse already
  speaking in ≥ 5/10 → drop the call barge-in and show the result without
  cutting Muse. If that adds nothing over Muse's own speech, stop entirely.
- **K3:** any near-miss phrase in §6 matches, or any fall-through path
  differs from `main` (source-wiring test) → stop until fixed.
- **K4:** the flash delta is > 16 KB or the image is over the slot limit.
- **K5:** the build needs edits to #43-owned regions before #43 merges → wait
  for the merge; don't fork #43's lines.
- **K6:** the session cap is hit with the matcher not green on host → ship
  the matcher alone, with Kconfig off. No integration.

---

## 8. Collision map with PR #43

PR #43 touches `components/muse/{Kconfig, muse_input.c, muse_ui.c, muse_ui.h, muse_voice.c}`,
`devices/sdkconfig.pam-puck`, `docs/pam-puck.md`, and tests
(`test_call_mode_default_avatar.py`, `test_pam_wave_charm.py` new;
`test_muse_photo_note.py`, `test_watcher_software_aec.py` edited).

| Instant-actions file | Overlaps #43? | When |
|---|---|---|
| `components/muse/muse_instant.{c,h}` (new) | No | **Now** |
| `tests/instant_actions_harness.c`, `tests/test_instant_actions.py` (new) | No | **Now** |
| `components/muse/muse_pam_apps_ui.c` (the `muse_pam_fx_rates()` accessor) and `muse_pam_apps_core.h`/new header declaration | No | **Now** |
| `components/muse/muse_voice_call.cpp` (call hook at `:1263`) | No | **Now** (Kconfig-gated; dead until the option exists) |
| `components/muse/muse_chat_session.cpp` (`M_HEARD` mark, `message.user` text read) | No | **Now** (the timing mark can ship first to measure K1) |
| `components/muse/CMakeLists.txt` (add `muse_instant.c` under `CONFIG_MUSE_PAM_BUILTIN_APPS`) | No | **Now** |
| `components/muse/Kconfig` (`MUSE_INSTANT_ACTIONS`) | **Yes**: #43 edits `MUSE_LONG_VOICE_NOTE` (`:114`) and adds `MUSE_AUX_TAP_INTERRUPTS_CALL` near `:1183` | **After #43 merges.** Put the new option in its own block away from both hunks (for example next to the `MUSE_PAM_*` options) |
| `devices/sdkconfig.pam-puck` (`CONFIG_MUSE_INSTANT_ACTIONS=y`) | **Yes**: #43 removes 3 keys and adds `MUSE_AUX_TAP_INTERRUPTS_CALL` | **After #43**; apply the one-line key-by-key rule against post-#43 main |
| `components/muse/muse_voice.c` (optional: dedicated instant event, keeping the local answer visible after Muse's reply) | **Yes**: #43 rewrites `finish_note()`, `record()`, `MAX_SECS` | **After #43**, and only if V1's caption-only display is not enough |
| `docs/pam-puck.md` (a short "Instant actions" section) | **Yes** (#43 edits the intro and notes) | **After #43** |
| `muse_ui.c` / `muse_ui.h` / `muse_input.c` | Not needed by V1 | — |

**Sequencing:**
1. PR A (now, on `main`): matcher, host tests, rates accessor, the `M_HEARD`
   timing mark, and the Kconfig-gated hooks in `muse_voice_call.cpp` and
   `muse_chat_session.cpp`. The option has no Kconfig symbol yet, so
   the hooks are guarded `#if defined(CONFIG_MUSE_INSTANT_ACTIONS) && CONFIG_MUSE_INSTANT_ACTIONS` (safe under `-Wundef`) and compile out, so the firmware is identical. Because of
   the missing symbol, the `M_HEARD` mark should be unconditional (log-only).
2. Measure K1 and K2 with a local dev build that defines the option, after #43 is flashed.
3. PR B (after #43 merges, rebased): the Kconfig option, the one sdkconfig line,
   the docs, and the `muse_voice.c` polish if needed. Run the audit table and the
   key-by-key rule.
