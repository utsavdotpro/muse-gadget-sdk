/*
 * Copyright (c) Meta Platforms, Inc. and affiliates.
 * Licensed under the Apache License, Version 2.0.
 */
#include "muse_work_status.h"

#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "muse_lang.h"
#include "muse_theme_lvgl.h"

#define WORK_MAX 4
#define WORK_TITLE 64
#define WORK_JSON_MAX 1024

typedef enum { WORK_PROGRESS, WORK_WAITING, WORK_DONE, WORK_BLOCKED } work_state_t;
typedef struct {
    char title[WORK_TITLE];
    work_state_t state;
} work_item_t;
typedef struct {
    work_item_t item[WORK_MAX];
    unsigned count;
    bool received;
    int64_t received_us;
} work_snapshot_t;

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static uint32_t s_epoch = 1;
static work_snapshot_t s_snapshot;
static lv_obj_t *s_title[WORK_MAX], *s_state[WORK_MAX], *s_age;

uint32_t muse_work_status_epoch(void)
{
    portENTER_CRITICAL(&s_lock);
    uint32_t epoch = s_epoch;
    portEXIT_CRITICAL(&s_lock);
    return epoch;
}

void muse_work_status_forget(void)
{
    portENTER_CRITICAL(&s_lock);
    s_epoch++;
    memset(&s_snapshot, 0, sizeof(s_snapshot));
    portEXIT_CRITICAL(&s_lock);
}

static bool work_state(const char *text, work_state_t *out)
{
    static const char *const names[] = { "in_progress", "waiting_for_utsav", "done", "blocked" };
    for (unsigned i = 0; i < WORK_MAX; i++) {
        if (!strcmp(text, names[i])) {
            *out = (work_state_t)i;
            return true;
        }
    }
    return false;
}

bool muse_work_status_receive(const char *json, uint32_t epoch)
{
    if (!json || strnlen(json, WORK_JSON_MAX + 1) > WORK_JSON_MAX) return false;
    const char *end = NULL;
    cJSON *root = cJSON_ParseWithLengthOpts(json, strlen(json) + 1, &end, false);
    while (end && (*end == ' ' || *end == '\t' || *end == '\r' || *end == '\n')) end++;
    if (!cJSON_IsArray(root) || !end || *end) {
        cJSON_Delete(root);
        return false;
    }
    work_snapshot_t next = {0};
    bool valid = true;
    for (cJSON *item = root->child; item; item = item->next) {
        cJSON *title = cJSON_GetObjectItem(item, "title");
        cJSON *state = cJSON_GetObjectItem(item, "status");
        if (next.count == WORK_MAX || !cJSON_IsObject(item) || !cJSON_IsString(title) ||
            !title->valuestring || !title->valuestring[0] || strlen(title->valuestring) >= WORK_TITLE ||
            !cJSON_IsString(state) || !state->valuestring ||
            !work_state(state->valuestring, &next.item[next.count].state)) {
            valid = false;
            break;
        }
        for (const unsigned char *p = (const unsigned char *)title->valuestring; *p; p++) {
            if (*p < 0x20 || *p == 0x7f) valid = false;
        }
        if (!valid) break;
        memcpy(next.item[next.count].title, title->valuestring, strlen(title->valuestring) + 1);
        next.count++;
    }
    cJSON_Delete(root);
    if (!valid) return false;
    next.received = true;
    next.received_us = esp_timer_get_time();
    portENTER_CRITICAL(&s_lock);
    bool current = epoch == s_epoch;
    if (current) s_snapshot = next;
    portEXIT_CRITICAL(&s_lock);
    return current;
}

static void work_age(char *out, size_t cap, bool received, int64_t then, int64_t now)
{
    if (!received) {
        snprintf(out, cap, "Awaiting Pam");
        return;
    }
    int64_t seconds = (now - then) / 1000000;
    if (seconds < 0) seconds = 0;
    if (seconds < 120) snprintf(out, cap, "Received %llds ago", (long long)seconds);
    else snprintf(out, cap, "Stale - received %lldm ago", (long long)(seconds / 60));
}

static lv_obj_t *label(lv_obj_t *parent, int x, int y, int width, const lv_font_t *font)
{
    lv_obj_t *obj = lv_label_create(parent);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_width(obj, width);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    return obj;
}

lv_obj_t *muse_work_status_build(lv_obj_t *tileview)
{
    lv_obj_t *tile = lv_tileview_add_tile(tileview, 1, 0, LV_DIR_HOR);
    lv_obj_set_style_bg_color(tile, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(tile, LV_OPA_COVER, 0);
    lv_obj_set_scrollbar_mode(tile, LV_SCROLLBAR_MODE_OFF);

    lv_obj_t *grid = lv_obj_create(tile);
    lv_obj_remove_style_all(grid);
    lv_obj_set_size(grid, 320, 320);
    lv_obj_center(grid);
    lv_obj_remove_flag(grid, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    lv_obj_t *heading = label(grid, 8, 4, 304, &lv_font_unscii_16);
    lv_label_set_text(heading, muse_lang_menu("PAM WORK"));
    lv_obj_set_style_text_color(heading, lv_color_hex(0xd8d2ff), 0);
    for (unsigned i = 0; i < 2; i++) {
        lv_obj_t *line = lv_obj_create(grid);
        lv_obj_remove_style_all(line);
        lv_obj_set_pos(line, i ? 0 : 159, i ? 158 : 36);
        lv_obj_set_size(line, i ? 320 : 1, i ? 1 : 246);
        lv_obj_set_style_bg_color(line, lv_color_hex(0x45404f), 0);
        lv_obj_set_style_bg_opa(line, LV_OPA_COVER, 0);
        lv_obj_remove_flag(line, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
    for (unsigned i = 0; i < WORK_MAX; i++) {
        int x = (int)(i % 2) * 160 + 8;
        int y = (int)(i / 2) * 124 + 42;
        s_title[i] = label(grid, x, y, 144, &lv_font_montserrat_20);
        lv_obj_set_height(s_title[i], 58);
        lv_label_set_long_mode(s_title[i], LV_LABEL_LONG_MODE_DOTS);
        lv_obj_set_style_text_color(s_title[i], lv_color_white(), 0);
        s_state[i] = label(grid, x, y + 67, 144, &lv_font_montserrat_16);
    }
    s_age = label(grid, 8, 300, 304, &lv_font_montserrat_16);
    lv_obj_set_style_text_color(s_age, lv_color_hex(0xb9b2ca), 0);
    muse_work_status_tick();
    return tile;
}

void muse_work_status_tick(void)
{
    if (!s_age) return;
    work_snapshot_t snapshot;
    portENTER_CRITICAL(&s_lock);
    snapshot = s_snapshot;
    portEXIT_CRITICAL(&s_lock);
    static const char *const names[] = { "In progress", "Waiting for you", "Done", "Blocked" };
    static const uint32_t colors[] = { 0x8bc4ff, 0xffd184, 0xa2e2ad, 0xffa4a4 };
    for (unsigned i = 0; i < WORK_MAX; i++) {
        bool have = snapshot.received && i < snapshot.count;
        const char *title = have ? snapshot.item[i].title : muse_lang_menu("No item");
        const char *state = have ? muse_lang_menu(names[snapshot.item[i].state]) : "";
        if (strcmp(lv_label_get_text(s_title[i]), title)) {
            lv_obj_set_style_text_font(s_title[i], muse_lang_label_font(title, &lv_font_montserrat_20), 0);
            lv_label_set_text(s_title[i], title);
        }
        if (strcmp(lv_label_get_text(s_state[i]), state)) {
            lv_label_set_text(s_state[i], state);
            lv_obj_set_style_text_color(s_state[i], lv_color_hex(have ? colors[snapshot.item[i].state] : 0xb9b2ca), 0);
        }
    }
    char text[64];
    work_age(text, sizeof(text), snapshot.received, snapshot.received_us, esp_timer_get_time());
    if (strcmp(lv_label_get_text(s_age), text)) lv_label_set_text(s_age, text);
}
