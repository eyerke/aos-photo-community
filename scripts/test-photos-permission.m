// Exercise the real wait loop without requesting access to the host library.
#import "../src-tauri/src/photos.m"
#include <assert.h>

static int cancel(void) { return 1; }
static int proceed(void) { return 0; }

int main(void) {
    @autoreleasepool {
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        assert(wait_for_photos_permission(sem, cancel, 120) == 0);
        assert(wait_for_photos_permission(sem, proceed, 0.01) == -3);
        dispatch_semaphore_signal(sem);
        assert(wait_for_photos_permission(sem, cancel, 120) == 0);
        dispatch_semaphore_signal(sem);
        assert(wait_for_photos_permission(sem, proceed, 120) == 1);
        puts("Photos permission cancellation, timeout and both reply paths passed");
    }
}
