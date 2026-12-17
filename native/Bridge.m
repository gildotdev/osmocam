// Linked into the containing Tauri app. SystemExtensions requires requests
// from that process. All CMIO queue operations run on the engine reader.
#import <Foundation/Foundation.h>
#import <SystemExtensions/SystemExtensions.h>
#import <CoreMediaIO/CMIOHardware.h>
#import <CoreMedia/CoreMedia.h>
#import <CoreVideo/CoreVideo.h>

static NSString *const identifier = @"dev.gildot.osmocam.camera";
static void (*report)(const char *);

@interface Approval : NSObject <OSSystemExtensionRequestDelegate>
@end
@implementation Approval
- (void)requestNeedsUserApproval:(OSSystemExtensionRequest *)request {
    report("Allow OsmoCam in System Settings → Login Items & Extensions → Camera Extensions (or Privacy & Security).");
}
- (OSSystemExtensionReplacementAction)request:(OSSystemExtensionRequest *)request
    actionForReplacingExtension:(OSSystemExtensionProperties *)old
    withExtension:(OSSystemExtensionProperties *)newVersion {
    return OSSystemExtensionReplacementActionReplace;
}
- (void)request:(OSSystemExtensionRequest *)request didFinishWithResult:(OSSystemExtensionRequestResult)result {
    report(result == OSSystemExtensionRequestCompleted ? "Camera extension updated" : "Restart macOS to finish camera setup");
}
- (void)request:(OSSystemExtensionRequest *)request didFailWithError:(NSError *)error {
    report(error.localizedDescription.UTF8String);
}
@end

void camera_request(bool install, void (*notify)(const char *)) {
    dispatch_async(dispatch_get_main_queue(), ^{
        static Approval *delegate;
        if (!delegate) delegate = [Approval new];
        report = notify;
        NSString *extension = [NSString stringWithFormat:@"Contents/Library/SystemExtensions/%@.systemextension", identifier];
        if (![NSFileManager.defaultManager fileExistsAtPath:[NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:extension]]) {
            report("Preview build · Install a signed OsmoCam build to enable the virtual camera.");
            return;
        }
        OSSystemExtensionRequest *request = install ?
            [OSSystemExtensionRequest activationRequestForExtension:identifier queue:dispatch_get_main_queue()] :
            [OSSystemExtensionRequest deactivationRequestForExtension:identifier queue:dispatch_get_main_queue()];
        request.delegate = delegate;
        [OSSystemExtensionManager.sharedManager submitRequest:request];
    });
}

static CMIOObjectID device, stream;
static CMSimpleQueueRef queue;
static CVPixelBufferPoolRef pool;

static NSArray<NSNumber *> *objects(CMIOObjectID parent, CMIOObjectPropertySelector selector) {
    CMIOObjectPropertyAddress address = {selector, kCMIOObjectPropertyScopeGlobal, kCMIOObjectPropertyElementMain};
    UInt32 size = 0;
    if (CMIOObjectGetPropertyDataSize(parent, &address, 0, NULL, &size) || !size) return @[];
    NSMutableData *data = [NSMutableData dataWithLength:size];
    if (CMIOObjectGetPropertyData(parent, &address, 0, NULL, size, &size, data.mutableBytes)) return @[];
    NSMutableArray *result = [NSMutableArray array];
    for (UInt32 i = 0; i < size / sizeof(CMIOObjectID); ++i)
        [result addObject:@(((CMIOObjectID *)data.bytes)[i])];
    return result;
}

static bool openSink(void) {
    CMIOObjectPropertyAddress uid = {kCMIODevicePropertyDeviceUID, kCMIOObjectPropertyScopeGlobal, 0};
    for (NSNumber *candidate in objects(kCMIOObjectSystemObject, kCMIOHardwarePropertyDevices)) {
        CFStringRef value = NULL;
        UInt32 size = sizeof(value);
        if (CMIOObjectGetPropertyData(candidate.unsignedIntValue, &uid, 0, NULL, size, &size, &value)) continue;
        NSString *name = CFBridgingRelease(value);
        if (![name.uppercaseString isEqualToString:@"2EC26E41-5EA2-4E05-88FF-17CCF21DB0AD"]) continue;
        device = candidate.unsignedIntValue;
        NSArray *streams = objects(device, kCMIODevicePropertyStreams);
        if (streams.count != 2) return false;
        // The extension registers the source first, then the app's sink.
        stream = [streams.lastObject unsignedIntValue];
        if (CMIOStreamCopyBufferQueue(stream, NULL, NULL, &queue) || !queue) return false;
        if (!CMIODeviceStartStream(device, stream)) return true;
        CFRelease(queue);
        queue = NULL;
    }
    return false;
}

void camera_stop(void) {
    if (queue) {
        CMIODeviceStopStream(device, stream);
        CFRelease(queue);
        queue = NULL;
    }
    if (pool) { CVPixelBufferPoolRelease(pool); pool = NULL; }
}

bool camera_frame(const unsigned char *bytes) {
    @autoreleasepool {
        if (!queue && !openSink()) return false;
        if (CMSimpleQueueGetFullness(queue) >= 1) return true;
        if (!pool) {
            NSDictionary *attrs = @{(id)kCVPixelBufferWidthKey:@1280, (id)kCVPixelBufferHeightKey:@720,
                (id)kCVPixelBufferPixelFormatTypeKey:@(kCVPixelFormatType_32BGRA),
                (id)kCVPixelBufferIOSurfacePropertiesKey:@{}};
            if (CVPixelBufferPoolCreate(NULL, NULL, (__bridge CFDictionaryRef)attrs, &pool)) return false;
        }
        CVPixelBufferRef image = NULL;
        if (CVPixelBufferPoolCreatePixelBuffer(NULL, pool, &image)) return false;
        CVPixelBufferLockBaseAddress(image, 0);
        for (int y=0; y<720; ++y)
            memcpy((char *)CVPixelBufferGetBaseAddress(image) + y*CVPixelBufferGetBytesPerRow(image),
                   bytes + y*5120, 5120);
        CVPixelBufferUnlockBaseAddress(image, 0);
        CMVideoFormatDescriptionRef format = NULL;
        CMSampleBufferRef sample = NULL;
        CMSampleTimingInfo timing = {CMTimeMake(1,30), CMClockGetTime(CMClockGetHostTimeClock()), kCMTimeInvalid};
        if (!CMVideoFormatDescriptionCreateForImageBuffer(NULL, image, &format)) {
            CMSampleBufferCreateReadyWithImageBuffer(NULL, image, format, &timing, &sample);
            CFRelease(format);
        }
        CVPixelBufferRelease(image);
        if (!sample) return false;
        if (CMSimpleQueueEnqueue(queue, sample)) { CFRelease(sample); return false; }
        return true; // CMIO consumes the retained sample.
    }
}
