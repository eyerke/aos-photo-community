// Read-only wedding scene tags. No face identity, recognition or online requests.
#import <Vision/Vision.h>
#import <Foundation/Foundation.h>

int studio_scene(const char *path, char *out, int capacity) {
    @autoreleasepool {
        if (!path || !out || capacity <= 0) return -1;
        NSURL *file = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path]];
        VNClassifyImageRequest *labels = [VNClassifyImageRequest new];
        VNDetectFaceRectanglesRequest *faces = [VNDetectFaceRectanglesRequest new];
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithURL:file options:@{}];
        if (![handler performRequests:@[labels,faces] error:nil]) return -1;
        NSMutableArray *tags = [NSMutableArray array];
        for (VNClassificationObservation *tag in labels.results) {
            if (tag.confidence >= .09 && tags.count < 14) [tags addObject:tag.identifier];
        }
        double largest = 0;
        for (VNFaceObservation *face in faces.results)
            largest = MAX(largest,face.boundingBox.size.width * face.boundingBox.size.height);
        NSDictionary *scene = @{@"tags":tags, @"faces":@(faces.results.count), @"area":@(largest)};
        NSData *json = [NSJSONSerialization dataWithJSONObject:scene options:0 error:nil];
        if (!json || json.length >= capacity) return -1;
        memcpy(out,json.bytes,json.length);
        out[json.length]=0;
        return 0;
    }
}
