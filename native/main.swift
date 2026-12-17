// OsmoCam's Core Media I/O extension. CMIO transports IOSurface-backed
// buffers between the Mac app's sink and camera clients' source.
import Foundation
import CoreMediaIO
import CoreMedia
import CoreVideo
import IOKit.audio

let interval = CMTime(value: 1, timescale: 30)
var descriptionRef: CMVideoFormatDescription?
guard CMVideoFormatDescriptionCreate(allocator: kCFAllocatorDefault,
    codecType: kCVPixelFormatType_32BGRA, width: 1280, height: 720,
    extensions: nil, formatDescriptionOut: &descriptionRef) == noErr else { fatalError() }
let format = CMIOExtensionStreamFormat(formatDescription: descriptionRef!,
    maxFrameDuration: interval, minFrameDuration: interval, validFrameDurations: nil)

final class Endpoint: NSObject, CMIOExtensionStreamSource {
    var stream: CMIOExtensionStream!
    let sink: Bool
    var client: CMIOExtensionClient?
    var starts = 0
    var timer: DispatchSourceTimer?
    var pending = false
    let formats = [format]

    init(_ input: Bool, _ uuid: String) {
        sink = input
        super.init()
        stream = CMIOExtensionStream(localizedName: input ? "OsmoCam Input" : "OsmoCam Video",
            streamID: UUID(uuidString: uuid)!, direction: input ? .sink : .source,
            clockType: .hostTime, source: self)
    }

    var availableProperties: Set<CMIOExtensionProperty> {
        var keys: Set<CMIOExtensionProperty> = [.streamActiveFormatIndex, .streamFrameDuration]
        if sink { keys.formUnion([.streamSinkBufferQueueSize, .streamSinkBuffersRequiredForStartup]) }
        return keys
    }
    func streamProperties(forProperties keys: Set<CMIOExtensionProperty>) throws -> CMIOExtensionStreamProperties {
        let p = CMIOExtensionStreamProperties(dictionary: [:])
        p.activeFormatIndex = 0
        p.frameDuration = interval
        if sink {
            p.sinkBufferQueueSize = 2
            p.sinkBuffersRequiredForStartup = 1
        }
        return p
    }
    func setStreamProperties(_ properties: CMIOExtensionStreamProperties) throws {}
    func authorizedToStartStream(for client: CMIOExtensionClient) -> Bool {
        if sink {
            guard starts == 0 else { return false }
            self.client = client
        }
        return true
    }
    func startStream() throws {
        starts += 1
        guard sink, starts == 1 else { return }
        let clock = DispatchSource.makeTimerSource(queue: .main)
        clock.schedule(deadline: .now(), repeating: .nanoseconds(1_000_000_000 / 30))
        clock.setEventHandler { [weak self] in self?.consume() }
        timer = clock
        clock.resume()
    }
    func stopStream() throws {
        starts = max(0, starts - 1)
        if starts == 0 {
            timer?.cancel()
            timer = nil
            client = nil
            pending = false
        }
    }
    func consume() {
        guard let owner = client, !pending else { return }
        pending = true
        stream.consumeSampleBuffer(from: owner) { sample, sequence, flags, _, _ in
            DispatchQueue.main.async {
                guard self.client === owner else { return }
                self.pending = false
                guard let sample = sample else { return }
                let now = DispatchTime.now().uptimeNanoseconds
                if output.starts > 0 {
                    output.stream.send(sample, discontinuity: flags, hostTimeInNanoseconds: now)
                }
                self.stream.notifyScheduledOutputChanged(CMIOExtensionScheduledOutput(
                    sequenceNumber: sequence, hostTimeInNanoseconds: now))
            }
        }
    }
}

let output = Endpoint(false, "63BFAB63-A586-4732-9266-9EC8D580B756")
let input = Endpoint(true, "AE39D007-8814-4A35-BD17-BA3033AC23D3")

final class Camera: NSObject, CMIOExtensionDeviceSource {
    lazy var device = CMIOExtensionDevice(localizedName: "OsmoCam Virtual Camera",
        deviceID: UUID(uuidString: "2EC26E41-5EA2-4E05-88FF-17CCF21DB0AD")!,
        legacyDeviceID: nil, source: self)
    var availableProperties: Set<CMIOExtensionProperty> { [.deviceModel, .deviceTransportType] }
    func deviceProperties(forProperties keys: Set<CMIOExtensionProperty>) throws -> CMIOExtensionDeviceProperties {
        let p = CMIOExtensionDeviceProperties(dictionary: [:])
        p.model = "OsmoCam"
        p.transportType = kIOAudioDeviceTransportTypeVirtual
        return p
    }
    func setDeviceProperties(_ properties: CMIOExtensionDeviceProperties) throws {}
}

final class Provider: NSObject, CMIOExtensionProviderSource {
    lazy var provider = CMIOExtensionProvider(source: self, clientQueue: .main)
    var availableProperties: Set<CMIOExtensionProperty> { [.providerName, .providerManufacturer] }
    func connect(to client: CMIOExtensionClient) throws {}
    func disconnect(from client: CMIOExtensionClient) {}
    func providerProperties(forProperties keys: Set<CMIOExtensionProperty>) throws -> CMIOExtensionProviderProperties {
        let p = CMIOExtensionProviderProperties(dictionary: [:])
        p.name = "OsmoCam"
        p.manufacturer = "OsmoCam"
        return p
    }
    func setProviderProperties(_ properties: CMIOExtensionProviderProperties) throws {}
}

let service = Provider()
let camera = Camera()
try camera.device.addStream(output.stream)
try camera.device.addStream(input.stream)
try service.provider.addDevice(camera.device)
CMIOExtensionProvider.startService(provider: service.provider)
dispatchMain()
