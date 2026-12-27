# Copyright (c) Meta Platforms, Inc. and affiliates.
# Licensed under the Apache License, Version 2.0.

"""Exercise the actual work-status receiver and its freshness calculation."""

import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WorkStatusTest(unittest.TestCase):
    def test_snapshot_validation_freshness_and_owner_change(self):
        source = (ROOT / "components/muse/muse_work_status.c").read_text()
        model = source[source.index("#define WORK_MAX"):source.index("static lv_obj_t *label")]
        app = (ROOT / "main/app.c").read_text()
        start = app.index('#if CONFIG_MUSE_PAM_WORK_STATUS\n    if (strcmp(command, "pam.work_status")')
        handler = app[start:app.index("#endif", start) + len("#endif")]
        code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "cJSON.h"
typedef int portMUX_TYPE;
typedef int lv_obj_t;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) ((void)(p))
#define portEXIT_CRITICAL(p) ((void)(p))
static int64_t now;
static int64_t esp_timer_get_time(void) { return now; }
''' + model + r'''
#define CONFIG_MUSE_PAM_WORK_STATUS 1
static uint32_t live_session;
static uint32_t noise_ctrl_session_live(void) { return live_session; }
static uint32_t noise_ctrl_session_live_of(uint32_t generation) { return generation; }
static cJSON *command_error(const char *code, const char *message) {
    (void)code; (void)message;
    cJSON *result = cJSON_CreateObject();
    cJSON_AddBoolToObject(result, "ok", false);
    return result;
}
static cJSON *handle(const char *command, cJSON *params, uint32_t session_generation) {
    uint32_t work_epoch = muse_work_status_epoch();
''' + handler + r'''
    return NULL;
}
int main(void) {
    (void)s_title; (void)s_state; (void)s_age;
    char age[64];
    uint32_t owner = muse_work_status_epoch();
    work_age(age, sizeof(age), false, 0, 0);
    assert(!strcmp(age, "Awaiting Pam"));
    now = 1234567;
    assert(muse_work_status_receive(
        "[{\"title\":\"First\",\"status\":\"in_progress\"},"
        "{\"title\":\"Second\",\"status\":\"waiting_for_utsav\"},"
        "{\"title\":\"Third\",\"status\":\"done\"},"
        "{\"title\":\"Fourth\",\"status\":\"blocked\"}]", owner));
    assert(s_snapshot.received && s_snapshot.count == 4 && s_snapshot.received_us == now);
    assert(!strcmp(s_snapshot.item[0].title, "First"));
    assert(s_snapshot.item[0].state == WORK_PROGRESS && s_snapshot.item[1].state == WORK_WAITING);
    assert(s_snapshot.item[2].state == WORK_DONE && s_snapshot.item[3].state == WORK_BLOCKED);
    work_age(age, sizeof(age), true, now, now + 119000000);
    assert(!strcmp(age, "Received 119s ago"));
    work_age(age, sizeof(age), true, now, now + 120000000);
    assert(!strcmp(age, "Stale - received 2m ago"));
    assert(!muse_work_status_receive("[{\"title\":\"bad\",\"status\":\"other\"}]", owner));
    assert(!muse_work_status_receive("[{\"title\":\"bad\\nname\",\"status\":\"done\"}]", owner));
    assert(!muse_work_status_receive("[{\"title\":\"\",\"status\":\"done\"}]", owner));
    assert(!muse_work_status_receive(
        "[{\"title\":\"1\",\"status\":\"done\"},{\"title\":\"2\",\"status\":\"done\"},"
        "{\"title\":\"3\",\"status\":\"done\"},{\"title\":\"4\",\"status\":\"done\"},"
        "{\"title\":\"5\",\"status\":\"done\"}]", owner));
    assert(!muse_work_status_receive(
        "[{\"title\":\"1234567890123456789012345678901234567890123456789012345678901234\","
        "\"status\":\"done\"}]", owner));
    assert(!muse_work_status_receive("[] trailing", owner));
    assert(!muse_work_status_receive("{}", owner));
    assert(s_snapshot.count == 4 && !strcmp(s_snapshot.item[0].title, "First"));
    muse_work_status_forget();
    assert(!s_snapshot.received && !s_snapshot.count);
    assert(!muse_work_status_receive("[]", owner));
    assert(muse_work_status_receive("[]", muse_work_status_epoch()));
    assert(s_snapshot.received && !s_snapshot.count);
    cJSON *params = cJSON_CreateObject();
    cJSON_AddStringToObject(params, "items_json", "[{\"title\":\"Live\",\"status\":\"done\"}]");
    live_session = 17;
    cJSON *result = handle("pam.work_status", params, 16);
    assert(!cJSON_IsTrue(cJSON_GetObjectItem(result, "ok")) && !s_snapshot.count);
    cJSON_Delete(result);
    result = handle("pam.work_status", params, 17);
    assert(cJSON_IsTrue(cJSON_GetObjectItem(result, "ok")));
    assert(s_snapshot.count == 1 && !strcmp(s_snapshot.item[0].title, "Live"));
    cJSON_Delete(result);
    cJSON_Delete(params);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "status.c").write_text(code)
            result = subprocess.run(
                [*shlex.split(os.environ.get("CC", "cc")), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                 "-I", str(ROOT / "tests/link_fakes"), str(path / "status.c"),
                 str(ROOT / "tests/link_fakes/cJSON.c"), "-o", str(path / "status")],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(path / "status")], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
