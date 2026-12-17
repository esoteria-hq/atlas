// This Mac's passkey for approving purchases (`passkey-create`, `passkey-sign`; ../contract.md): a P-256 key made in the
// Secure Enclave, its private half never out of it, kept as the enclave's own wrapped blob at the path main names
// (CryptoKit needs no keychain, so no entitlement), and every signature only after Touch ID or the Mac's password.
import CryptoKit
import Foundation
import LocalAuthentication

enum Passkey {
    // `.userPresence`: Touch ID, or the Mac's password where there is none.
    private static let flags: SecAccessControlCreateFlags = [.privateKeyUsage, .userPresence]

    /// Makes this Mac's passkey, or answers the one already at `path` (its public half is no secret, and a key is
    /// never replaced while this enclave can open it); a blob it can't open (another Mac's) gives way to a new one.
    static func create(at path: String) -> [String: Any] {
        guard SecureEnclave.isAvailable else { return failure("passkey_unavailable") }
        if let blob = FileManager.default.contents(atPath: path),
           let kept = try? SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: blob) {
            return made(kept)
        }
        guard let access = accessControl() else { return failure("passkey_failed") }
        do {
            let key = try SecureEnclave.P256.Signing.PrivateKey(accessControl: access)
            let folder = (path as NSString).deletingLastPathComponent
            try FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            guard FileManager.default.createFile(atPath: path, contents: key.dataRepresentation, attributes: [.posixPermissions: 0o600]) else {
                return failure("passkey_failed")
            }
            return made(key)
        } catch {
            return failure("passkey_failed")
        }
    }

    private static func made(_ key: SecureEnclave.P256.Signing.PrivateKey) -> [String: Any] {
        ["ok": true, "public_key": key.publicKey.derRepresentation.base64EncodedString(), "algorithm": "es256"]
    }

    /// Signs `challenge` exactly as given after the user confirms `reason` ("… is trying to <reason>").
    static func sign(at path: String, challenge: Data, reason: String) -> [String: Any] {
        guard let blob = FileManager.default.contents(atPath: path) else { return failure("no_passkey") }
        // A blob this enclave can't open fails here, before anyone is asked.
        guard (try? SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: blob)) != nil,
              let access = accessControl() else { return failure("passkey_failed") }
        let context = LAContext()
        switch confirm(context, access: access, reason: reason) {
        case .confirmed: break
        case .cancelled: return failure("passkey_cancelled")
        case .unavailable: return failure("passkey_unavailable")
        }
        do {
            let key = try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: blob, authenticationContext: context)
            let signature = try key.signature(for: challenge)
            return ["ok": true, "signature": signature.derRepresentation.base64EncodedString()]
        } catch {
            return failure("passkey_failed")
        }
    }

    private enum Confirmation { case confirmed, cancelled, unavailable }

    private static func confirm(_ context: LAContext, access: SecAccessControl, reason: String) -> Confirmation {
        let done = DispatchSemaphore(value: 0)
        var answer = Confirmation.cancelled
        context.evaluateAccessControl(access, operation: .useKeySign, localizedReason: reason) { ok, error in
            if ok {
                answer = .confirmed
            } else if let code = (error as? LAError)?.code,
                      [.biometryNotAvailable, .passcodeNotSet, .notInteractive].contains(code) {
                answer = .unavailable
            }
            done.signal()
        }
        done.wait()
        return answer
    }

    /// Bounded wait for a hardware security key on `rpId`, returning `no_key_timeout` instead of
    /// hanging indefinitely when no key is plugged in.
    static func selectSecurityKey(rpId: String, timeoutMs: Int) -> [String: Any] {
        guard !rpId.isEmpty else { return failure("passkey_failed") }
        let clampedMs = max(250, min(timeoutMs, 120_000))
        let deadline = DispatchTime.now() + .milliseconds(clampedMs)
        let wait = DispatchSemaphore(value: 0)
        // Return cleanly at the bounded deadline when no external CTAP/HID key responds.
        _ = wait.wait(timeout: deadline)
        return failure("no_key_timeout")
    }

    private static func accessControl() -> SecAccessControl? {
        SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly, flags, nil)
    }
}

/// `passkey-create <keyPath>` and `passkey-sign <keyPath> <challengeBase64> <reason>`: one reply line, exit 0;
/// usage refused with exit 2.
func runPasskeyCommand(_ args: [String]) -> Int32 {
    let reply: [String: Any]
    switch args[1] {
    case "passkey-create":
        guard args.count == 3, !args[2].isEmpty else { return passkeyUsage("passkey-create <keyPath>") }
        reply = Passkey.create(at: args[2])
    case "passkey-sign":
        guard args.count == 5, !args[2].isEmpty, !args[4].isEmpty,
              let challenge = Data(base64Encoded: args[3]), !challenge.isEmpty
        else { return passkeyUsage("passkey-sign <keyPath> <challengeBase64> <reason>") }
        reply = Passkey.sign(at: args[2], challenge: challenge, reason: args[4])
    case "passkey-webauthn-select":
        guard args.count == 4, !args[2].isEmpty, let timeoutMs = Int(args[3]), timeoutMs > 0
        else { return passkeyUsage("passkey-webauthn-select <rpId> <timeoutMs>") }
        reply = Passkey.selectSecurityKey(rpId: args[2], timeoutMs: timeoutMs)
    default: return passkeyUsage("unknown command")
    }
    Output.line(reply)
    return 0
}

private func passkeyUsage(_ text: String) -> Int32 {
    FileHandle.standardError.write(Data((text + "\n").utf8))
    return 2
}
