#import <AppKit/AppKit.h>
#import <Photos/Photos.h>

// The Rust worker always calls these off the main queue. No Photos request
// occurs until the person confirms the exact scope in a native dialog.
int aos_photos_confirm(size_t count) {
    @autoreleasepool {
        if (![NSBundle.mainBundle objectForInfoDictionaryKey:@"NSPhotoLibraryAddUsageDescription"]
            || [NSThread isMainThread]) return -2;
        __block BOOL confirmed = NO;
        dispatch_sync(dispatch_get_main_queue(), ^{
            NSAlert *alert = [NSAlert new];
            alert.messageText = [NSString stringWithFormat:@"Add %zu JPEG%@ to Photos?",
                                 count, count == 1 ? @"" : @"s"];
            alert.informativeText = @"This includes all JPEG versions in this export, with their saved metadata. iCloud Photos may sync them. AOS skips identical files it already added from this AOS library. It cannot check other imports or deletions in Photos.";
            [alert addButtonWithTitle:@"Cancel"];
            [alert addButtonWithTitle:@"Add to Photos"];
            confirmed = [alert runModal] == NSAlertSecondButtonReturn;
        });
        if (!confirmed) return 0;
        __block PHAuthorizationStatus status =
            [PHPhotoLibrary authorizationStatusForAccessLevel:PHAccessLevelAddOnly];
        if (status == PHAuthorizationStatusNotDetermined) {
            dispatch_semaphore_t done = dispatch_semaphore_create(0);
            [PHPhotoLibrary requestAuthorizationForAccessLevel:PHAccessLevelAddOnly
                handler:^(PHAuthorizationStatus result) {
                    status = result;
                    dispatch_semaphore_signal(done);
                }];
            dispatch_semaphore_wait(done, DISPATCH_TIME_FOREVER);
        }
        return (status == PHAuthorizationStatusAuthorized || status == PHAuthorizationStatusLimited) ? 1 : -1;
    }
}

int aos_photos_save(const unsigned char *bytes, size_t length, const char *filename) {
    @autoreleasepool {
        if ([NSThread isMainThread]) return 0;
        NSData *data = [NSData dataWithBytes:bytes length:length];
        NSString *name = [NSString stringWithUTF8String:filename];
        PHAssetResourceCreationOptions *options = [PHAssetResourceCreationOptions new];
        options.originalFilename = name;
        return [[PHPhotoLibrary sharedPhotoLibrary] performChangesAndWait:^{
            PHAssetCreationRequest *request = [PHAssetCreationRequest creationRequestForAsset];
            [request addResourceWithType:PHAssetResourceTypePhoto data:data options:options];
        } error:NULL] ? 1 : 0;
    }
}
