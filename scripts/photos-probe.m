#import <Photos/Photos.h>
#import <UIKit/UIKit.h>

#import "save.inc"

static void probe(NSString *arg) {
  @autoreleasepool {
    BOOL audit = [arg isEqual:@"read"];
    PHAuthorizationStatus auth = [PHPhotoLibrary
        authorizationStatusForAccessLevel:audit ? PHAccessLevelReadWrite
                                                : PHAccessLevelAddOnly];
    if (auth != PHAuthorizationStatusAuthorized) {
      printf("access %ld\n", (long)auth);
      exit(auth == PHAuthorizationStatusDenied ? 0 : 1);
    }
    if (!audit) {
      NSData *d = [NSData
          dataWithContentsOfFile:[NSBundle.mainBundle pathForResource:arg
                                                               ofType:@"jpg"]];
      BOOL ok =
          d.length &&
          aos_photos_save(d.bytes, d.length,
                          [arg stringByAppendingString:@".jpg"].UTF8String);
      printf("save %s %d\n", arg.UTF8String, ok);
      exit(ok ? 0 : 1);
    }
    PHFetchResult *r = [PHAsset fetchAssetsWithOptions:nil];
    int count = 0;
    for (PHAsset *photo in r) {
      for (PHAssetResource *asset in
           [PHAssetResource assetResourcesForAsset:photo]) {
        if (![asset.originalFilename hasPrefix:@"Apple-Proof-"])
          continue;
        NSString *destination = [NSHomeDirectory()
            stringByAppendingPathComponent:asset.originalFilename];
        NSMutableData *received = [NSMutableData new];
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block BOOL success = NO;
        [[PHAssetResourceManager defaultManager]
            requestDataForAssetResource:asset
            options:nil
            dataReceivedHandler:^(NSData *d) {
              [received appendData:d];
            }
            completionHandler:^(NSError *err) {
              success = !err;
              dispatch_semaphore_signal(done);
            }];
        if (dispatch_semaphore_wait(
                done, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC)) ||
            !success)
          exit(3);
        if (![received writeToFile:destination atomically:YES])
          exit(4);
        printf("matched %s %lu\n", asset.originalFilename.UTF8String,
               (unsigned long)received.length);
        count++;
      }
    }
    printf("verified %d library %lu\n", count, (unsigned long)r.count);
    exit(0);
  }
}
@interface Delegate : UIResponder <UIApplicationDelegate, UIWindowSceneDelegate>
@property(strong, nonatomic) UIWindow *window;
@end
@implementation Delegate
- (void)scene:(UIScene *)scene
    willConnectToSession:(UISceneSession *)session
                 options:(UISceneConnectionOptions *)options {
  self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
  self.window.rootViewController = [UIViewController new];
  [self.window makeKeyAndVisible];
  dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT, 0), ^{
    probe(NSProcessInfo.processInfo.arguments[1]);
  });
}
@end
int main(int argc, char **argv) {
  setbuf(stdout, NULL);
  @autoreleasepool {
    return UIApplicationMain(argc, argv, nil,
                             NSStringFromClass(Delegate.class));
  }
}
