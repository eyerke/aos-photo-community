// In-process Apple Vision bridge. RGB pixels stay in memory. Coordinates are
// returned in top-left image pixels, independent of the face bounding box.
#import <Vision/Vision.h>
#import <CoreGraphics/CoreGraphics.h>
#import <math.h>

static BOOL eyePoints(VNFaceLandmarkRegion2D *eye, CGSize size, float *out) {
    if (eye.pointCount < 4) return NO;
    const CGPoint *points = [eye pointsInImageOfSize:size];
    if (!points) return NO;
    // The widest pair defines the lid axis even when the subject tilts.
    CGPoint a = points[0], b = points[0];
    double span = 0;
    for (NSUInteger i = 0; i < eye.pointCount; i++) {
        for (NSUInteger j = i + 1; j < eye.pointCount; j++) {
            double distance = hypot(points[i].x-points[j].x, points[i].y-points[j].y);
            if (distance > span) { span = distance; a = points[i]; b = points[j]; }
        }
    }
    if (span < 6) return NO;
    if (a.x > b.x) { CGPoint tmp = a; a = b; b = tmp; }
    double nx = (a.y-b.y)/span, ny = (b.x-a.x)/span;
    double low = 0, high = 0;
    for (NSUInteger i = 0; i < eye.pointCount; i++) {
        double offset = (points[i].x-a.x)*nx + (points[i].y-a.y)*ny;
        low = fmin(low, offset);
        high = fmax(high, offset);
    }
    double x = (a.x+b.x)/2, y = (a.y+b.y)/2;
    CGPoint samples[] = {a,b,{x+nx*high,y+ny*high},{x+nx*low,y+ny*low}};
    for (int i=0;i<4;i++) {
        out[i*2] = samples[i].x;
        out[i*2+1] = size.height-samples[i].y;
    }
    return YES;
}

int aos_faces(const unsigned char *rgb, int width, int height, float *out, int capacity) {
    @autoreleasepool {
        if (!rgb || width <= 0 || height <= 0 || !out || capacity <= 0) return -1;
        CGColorSpaceRef color = CGColorSpaceCreateDeviceRGB();
        CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, rgb, (size_t)width*height*3, NULL);
        CGImageRef image = CGImageCreate(width,height,8,24,width*3,color,(CGBitmapInfo)kCGImageAlphaNone,
                                          provider,NULL,false,kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(color);
        if (!image) return -1;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
            VNDetectFaceLandmarksRequest *request = [VNDetectFaceLandmarksRequest new];
            if (![handler performRequests:@[request] error:nil]) return -1;
            int n = 0;
            for (VNFaceObservation *face in request.results) {
                if (n >= capacity) break;
                CGRect box = face.boundingBox;
                float *row = out + 24*n++;
                row[0]=box.origin.x; row[1]=1-CGRectGetMaxY(box);
                row[2]=box.size.width; row[3]=box.size.height;
                row[4]=face.yaw.floatValue; row[5]=face.pitch.floatValue; row[6]=face.roll.floatValue;
                CGSize size = CGSizeMake(width,height);
                row[7]=eyePoints(face.landmarks.leftEye,size,row+8) &&
                       eyePoints(face.landmarks.rightEye,size,row+16);
            }
            return n;
        } @catch (NSException *exception) { return -1; }
        @finally { CGImageRelease(image); }
    }
}

// Classify one user-requested preview and read visible text. The caller owns
// the output buffer. No file paths, persisted observations or network calls.
int aos_photo_suggestions(const unsigned char *rgb, int width, int height,
                          unsigned char *out, int capacity) {
    @autoreleasepool {
        if (!rgb || !out || width <= 0 || height <= 0 ||
            width > 2048 || height > 2048 || capacity <= 0) return -1;
        CGColorSpaceRef color = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        if (!color) return -1;
        CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, rgb, (size_t)width*height*3, NULL);
        if (!provider) { CGColorSpaceRelease(color); return -1; }
        CGImageRef image = CGImageCreate(width,height,8,24,width*3,color,(CGBitmapInfo)kCGImageAlphaNone,
                                         provider,NULL,false,kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(color);
        if (!image) return -1;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
            VNClassifyImageRequest *scene = [VNClassifyImageRequest new];
            VNRecognizeTextRequest *ocr = [VNRecognizeTextRequest new];
            ocr.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
            ocr.automaticallyDetectsLanguage = YES;
            ocr.usesLanguageCorrection = NO;
            if (![handler performRequests:@[scene,ocr] error:NULL]) return -1;
            NSMutableArray *labels = [NSMutableArray array];
            NSMutableArray *lines = [NSMutableArray array];
            for (VNClassificationObservation *item in scene.results) {
                if (item.confidence >= 0.35f) [labels addObject:item.identifier];
                if (labels.count == 12) break;
            }
            for (VNRecognizedTextObservation *item in ocr.results) {
                VNRecognizedText *top = [item topCandidates:1].firstObject;
                if (top && top.confidence >= 0.5f && top.string.length <= 160)
                    [lines addObject:top.string];
                if (lines.count == 32) break;
            }
            NSData *result = [NSJSONSerialization dataWithJSONObject:@{@"labels":labels,@"text":lines}
                                                              options:0 error:NULL];
            if (!result || result.length > (NSUInteger)capacity) return -1;
            memcpy(out, result.bytes, result.length);
            return (int)result.length;
        } @catch (NSException *exception) { return -1; }
        @finally { CGImageRelease(image); }
    }
}

// Each active engine operation owns its own token. The display may still sleep.
void *aos_begin_activity(const char *reason) {
    @autoreleasepool {
        if (!reason) return NULL;
        NSString *message = [NSString stringWithUTF8String:reason];
        if (!message) return NULL;
        id token = [NSProcessInfo.processInfo beginActivityWithOptions:
                    NSActivityUserInitiated | NSActivityIdleSystemSleepDisabled reason:message];
        return (__bridge_retained void *)token;
    }
}

void aos_end_activity(void *handle) {
    @autoreleasepool {
        if (handle) {
            id token = (__bridge_transfer id)handle;
            [NSProcessInfo.processInfo endActivity:token];
        }
    }
}

// Return a full-size, soft alpha matte for all foreground instances.
// The caller owns both buffers. No images leave this process.
#import <CoreVideo/CoreVideo.h>
int aos_foreground(const unsigned char *rgb, int width, int height, unsigned char *alpha) {
    @autoreleasepool {
        if (!rgb || !alpha || width < 1 || height < 1) return -1;
        CGColorSpaceRef color = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, rgb, (size_t)width*height*3, NULL);
        CGImageRef image = CGImageCreate(width,height,8,24,width*3,color,(CGBitmapInfo)kCGImageAlphaNone,
                                          provider,NULL,false,kCGRenderingIntentDefault);
        CGDataProviderRelease(provider);
        CGColorSpaceRelease(color);
        if (!image) return -1;
        CVPixelBufferRef mask = NULL;
        BOOL locked = NO;
        @try {
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
            VNGenerateForegroundInstanceMaskRequest *request = [VNGenerateForegroundInstanceMaskRequest new];
            if (![handler performRequests:@[request] error:nil]) return -1;
            VNInstanceMaskObservation *result = request.results.firstObject;
            if (!result.allInstances.count) return 0;
            mask = [result generateScaledMaskForImageForInstances:result.allInstances
                                                fromRequestHandler:handler error:nil];
            if (!mask || CVPixelBufferGetWidth(mask)!=width || CVPixelBufferGetHeight(mask)!=height ||
                CVPixelBufferGetPixelFormatType(mask)!=kCVPixelFormatType_OneComponent32Float) return -1;
            if (CVPixelBufferLockBaseAddress(mask,kCVPixelBufferLock_ReadOnly)!=kCVReturnSuccess) return -1;
            locked = YES;
            const unsigned char *base = CVPixelBufferGetBaseAddress(mask);
            size_t stride = CVPixelBufferGetBytesPerRow(mask);
            if (!base || stride < width*sizeof(float)) return -1;
            for (int y=0;y<height;y++) {
                const float *row = (const float *)(base+y*stride);
                for (int x=0;x<width;x++)
                    alpha[(size_t)y*width+x] = (unsigned char)lrintf(255*fminf(1,fmaxf(0,row[x])));
            }
            return (int)result.allInstances.count;
        } @catch (NSException *exception) { return -1; }
        @finally {
            if (locked) CVPixelBufferUnlockBaseAddress(mask,kCVPixelBufferLock_ReadOnly);
            if (mask) CVPixelBufferRelease(mask);
            CGImageRelease(image);
        }
    }
}
