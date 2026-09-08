// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "SondaApp",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "SondaApp", path: "Sources/SondaApp",
                          linkerSettings: [.linkedFramework("AppKit")])
    ]
)
