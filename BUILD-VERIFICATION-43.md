# Build verification for PR #43 (head b45f1693)

Pam will remove this file before merge. No PR-comment tool was available, so the evidence is committed here.

## 1. pam-puck firmware build: BLOCKED (not built)

Route: `espressif/idf@sha256:54278f2c...f555` (IDF v6.0.3, pinned in `.github/workflows/esp32.yml`). The image pulled from Docker Hub fine.

Command, run inside that container, from `esp32/`:

    idf.py -B build-pam-puck -DIDF_TARGET=esp32s3 -DSDKCONFIG=build-pam-puck/sdkconfig \
      -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;devices/sdkconfig.muse;devices/sdkconfig.muse-waveshare-s3-175c;devices/sdkconfig.pam-puck" build

Result: **BLOCKED at CMake configure.**

    ERROR: Cannot establish a connection to the component registry.
    URL: https://components-file.espressif.com/components/espressif/cjson.json

Hosts `components-file.espressif.com`, `components.espressif.com` and `dl.espressif.com` do not resolve (NXDOMAIN) in this sandbox. The project needs dozens of registry-only managed components (cjson, esp_lvgl_port, esp_codec_dev, esp-sr, ...). Fetching them by hand from GitHub was not attempted. No bin was produced, so there is no bin size or OTA headroom to report. The full build must run somewhere with registry access.

## 2. Host tests

From `esp32/`, with `HOST_SANITIZERS= python3 -m unittest tests.<module>`:

| module | result |
|---|---|
| test_avatar_settings | 1 run, OK |
| test_call_mode_default_avatar | 3 run, OK |
| test_calling_avatar | 1 run, OK |
| test_muse_call_lock | 9 run, OK |
| test_muse_component_sources | 6 run, OK |
| test_muse_ptt_ui (builds and runs `muse_ptt_frame_harness.c`) | 192 run, OK |

Total: 212 run, 0 failures. The full suite was not run.

Static check: `CONFIG_MUSE_AVATAR_PERSONAL_FIRST` is defined in `components/muse/Kconfig:36` and set `=y` in `devices/sdkconfig.pam-puck:10`. The new `#if` in `muse_ui.c` therefore compiles the personal-first branch for pam-puck.

## 3. Fix commit

No changes needed to source. The only commit is this evidence file.
