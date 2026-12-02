// Core Audio microphone owners, including browser helper processes, from old Atlas.
import AppKit
import CoreAudio
import Foundation
@available(macOS 14.2, *)
func micHolderBundleIDs() -> [String] {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyProcessObjectList,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )

    var dataSize: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(
        AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &dataSize
    ) == noErr else { return [] }

    let count = Int(dataSize) / MemoryLayout<AudioObjectID>.size
    guard count > 0 else { return [] }
    var processes = [AudioObjectID](repeating: 0, count: count)
    guard AudioObjectGetPropertyData(
        AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &dataSize, &processes
    ) == noErr else { return [] }

    var holders: [String] = []
    for process in processes {
        if processIsRunningInput(process), let pid = processPID(process),
           let bundleID = owningAppBundleID(startingAt: pid), !holders.contains(bundleID) {
            holders.append(bundleID)
        }
    }
    return holders
}

func owningAppBundleID(startingAt pid: pid_t) -> String? {
    var current = pid
    for _ in 0..<8 {
        if let bundleID = NSRunningApplication(processIdentifier: current)?.bundleIdentifier {
            return bundleID
        }
        guard let parent = parentPID(of: current), parent > 1, parent != current else {
            return nil
        }
        current = parent
    }
    return nil
}

func parentPID(of pid: pid_t) -> pid_t? {
    var info = kinfo_proc()
    var size = MemoryLayout<kinfo_proc>.stride
    var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
    guard sysctl(&mib, UInt32(mib.count), &info, &size, nil, 0) == 0, size > 0 else {
        return nil
    }
    return info.kp_eproc.e_ppid
}

func processIsRunningInput(_ process: AudioObjectID) -> Bool {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioProcessPropertyIsRunningInput,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var running: UInt32 = 0
    var size = UInt32(MemoryLayout<UInt32>.size)
    guard AudioObjectGetPropertyData(process, &address, 0, nil, &size, &running) == noErr else {
        return false
    }
    return running != 0
}

func processPID(_ process: AudioObjectID) -> pid_t? {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioProcessPropertyPID,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var pid: pid_t = 0
    var size = UInt32(MemoryLayout<pid_t>.size)
    guard AudioObjectGetPropertyData(process, &address, 0, nil, &size, &pid) == noErr else {
        return nil
    }
    return pid
}

