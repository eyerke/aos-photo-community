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
