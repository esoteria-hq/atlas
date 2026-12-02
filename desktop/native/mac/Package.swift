// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "atlas-helper",
    platforms: [.macOS(.v13)],
    targets: [
        .target(name: "Nemotron3", path: "Sources/Nemotron3", exclude: ["LICENSE"]),
        .executableTarget(name: "atlas-helper", dependencies: ["Nemotron3"], path: "Sources/atlas-helper")
    ]
)
