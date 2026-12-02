// atlas-helper (macOS): JSON-lines requests on stdin, replies and key events on stdout, per desktop/native/contract.md.
import AppKit

// Long meeting operations and the passkey's Touch ID wait use their own child process, beside the JSON-lines
// hotkey helper, so neither holds up a key event.
if CommandLine.arguments.count > 1 {
    let args = CommandLine.arguments
    // A fresh process reads every grant as macOS has it now: a long-running one keeps the answers
    // it read first (AXIsProcessTrusted's cache, CGPreflightScreenCaptureAccess) until it restarts.
    if args[1] == "permissions-now" {
        Output.line(System.permissions(request: nil, automationOf: Array(args.dropFirst(2))))
        exit(0)
    }
    exit(args[1].hasPrefix("passkey-") ? runPasskeyCommand(args) : runMeetingCommand(args))
}

Announce.launch()
// Requests are answered one at a time, in order, on one background queue, while the main run loop
// delivers the key tap's events: an app-* command, `window-text` and `clock` run on that queue, so a slow
// app (a state read, a launch, a wait, a long page) never holds a keystroke; any other command may
// touch the key tap or the focus watch and runs on the main thread. Every stdout line is written from the main thread, so no event lands in a reply.
let requests = DispatchQueue(label: "atlas.helper.requests")
// Before the first request, as the first press after start asks `frontmost` at once.
FrontWindow.warmEachFrontApp()
if let front = NSWorkspace.shared.frontmostApplication?.processIdentifier {
    requests.async { FrontWindow.warm(front, within: .milliseconds(250)) }
}
Thread.detachNewThread {
    while let line = readLine() {
        requests.async {
            if let pause = AppCommands.wait(line) { Thread.sleep(forTimeInterval: pause) }
            let reply =
                Commands.runsOffMain(line)
                ? Commands.handle(line) : DispatchQueue.main.sync { Commands.handle(line) }
            DispatchQueue.main.async { Output.line(reply) }
        }
    }
    // stdin closed: the desktop is gone, and a system-wide key tap must not outlive it.
    requests.async { DispatchQueue.main.async { exit(0) } }
}
CFRunLoopRun()
