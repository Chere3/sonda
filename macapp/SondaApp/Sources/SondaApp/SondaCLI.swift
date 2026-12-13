import Foundation

/// Puente con el CLI de Python. La app no duplica lógica: pregunta y muestra.
enum SondaCLI {
    /// La ruta la escribe `sonda app install` en ~/.sonda/cli_path.
    static var binary: String {
        let stored = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".sonda/cli_path")
        if let p = try? String(contentsOf: stored, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
           FileManager.default.isExecutableFile(atPath: p) {
            return p
        }
        return "/usr/local/bin/sonda"
    }

    @discardableResult
    static func run(_ args: [String]) throws -> Data {
        let task = Process()
        task.executableURL = URL(fileURLWithPath: binary)
        task.arguments = args
        let out = Pipe(), err = Pipe()
        task.standardOutput = out
        task.standardError = err
        try task.run()
        let data = out.fileHandleForReading.readDataToEndOfFile()
        let errData = err.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        if task.terminationStatus != 0 {
            throw SondaError.cli(String(data: errData, encoding: .utf8) ?? "error \(task.terminationStatus)")
        }
        return data
    }

    static func decode<T: Decodable>(_ type: T.Type, _ args: [String]) throws -> T {
        try JSONDecoder().decode(type, from: run(args))
    }
}

enum SondaError: LocalizedError {
    case cli(String)
    var errorDescription: String? {
        if case .cli(let m) = self { return m.isEmpty ? "El comando falló." : m }
        return nil
    }
}

// MARK: - Modelos

struct Week: Decodable {
    var weekStart: String?
    var genre: String?
    var reason: String?
    var dossier: String?
    var spotifyURL: String?
    var ytmusicURL: String?
    var status: String?
    var rating: Double?
    var color: [Int]?
    var example: String?
    var previewURL: String?

    enum CodingKeys: String, CodingKey {
        case weekStart = "week_start", genre, reason, dossier
        case spotifyURL = "spotify_url", ytmusicURL = "ytmusic_url"
        case status, rating, color, example, previewURL = "preview_url"
    }

    var isEmpty: Bool { genre == nil }

    /// Las métricas del modelo vienen serializadas como JSON dentro de `reason`.
    var metrics: Metrics? {
        guard let reason, let data = reason.data(using: .utf8) else { return nil }
        return try? JSONDecoder().decode(Metrics.self, from: data)
    }
}

struct Metrics: Decodable {
    var rareza: Double?
    var prediccion: Double?
    var incertidumbre: Double?
    var novedad: Double?
    var puente: [String]?
}

struct HistoryEntry: Decodable, Identifiable {
    var weekStart: String
    var genre: String
    var rating: Double?
    var spotifyURL: String?

    var id: String { weekStart }
    enum CodingKeys: String, CodingKey {
        case weekStart = "week_start", genre, rating, spotifyURL = "spotify_url"
    }
}

/// Salida de `sonda graph --json`: x/y ya vienen calculadas en 0..1.
struct TasteGraph: Decodable {
    var nodes: [GraphNode] = []
    var links: [GraphLink] = []
}

struct GraphNode: Decodable {
    var name: String
    var feedback: Double
    var explicit: Bool
    var cluster: Int
    var x: Double
    var y: Double
    var color: [Int]
}

struct GraphLink: Decodable {
    var source: Int
    var target: Int
    var similarity: Double
    var strength: Double
    var feedback: Double
}
