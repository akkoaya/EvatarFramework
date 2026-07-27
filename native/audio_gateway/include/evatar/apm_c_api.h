#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void* evatar_apm_handle;

evatar_apm_handle evatar_apm_create(void);
void evatar_apm_destroy(evatar_apm_handle handle);
int evatar_apm_process_reverse(evatar_apm_handle handle, const int16_t* samples_480);
int evatar_apm_process_capture(evatar_apm_handle handle, int16_t* samples_480, int stream_delay_ms);
const char* evatar_apm_error(evatar_apm_handle handle);
const char* evatar_apm_create_error(void);

#ifdef __cplusplus
}
#endif
