// swift-tools-version: 5.9
import PackageDescription

// The parser and report model also run without an iPhone, adapter or network.
let package = Package(
    name: "PocketCore",
    platforms: [.macOS(.v12), .iOS(.v16)],
    targets: [
        .target(name: "PocketCore", path: "Core"),
        .testTarget(name: "PocketCoreTests", dependencies: ["PocketCore"], path: "Tests")
    ]
)
