import AppKit
import Foundation
import SwiftUI

@MainActor
final class Store: ObservableObject {
    @Published var week = Week()
    @Published var history: [HistoryEntry] = []
    @Published var busy = false
    @Published var error: String?
    @Published var statusLine = ""
    @Published var graph = TasteGraph()
    @Published var showGraph = false

    private var player: Process?
    /// Día en que ya se intentó armar la semana sola; evita reintentar en bucle si falla.
    private var autoRunDay: String?

    /// Carga al arrancar y no al abrir el menú: si el Mac estaba apagado el viernes,
    /// launchd se salta el disparo y la semana sólo se arma si la app lo nota.
    init() { reload() }

    var accent: Color {
        guard let c = week.color, c.count == 3 else { return .accentColor }
        return Color(.sRGB, red: Double(c[0]) / 255, green: Double(c[1]) / 255,
                     blue: Double(c[2]) / 255)
    }

    func reload() {
        do {
            week = try SondaCLI.decode(Week.self, ["week", "--json"])
            history = try SondaCLI.decode([HistoryEntry].self, ["history", "--json", "--limit", "12"])
            error = nil
            catchUp()
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Si la semana en curso no tiene género, corre el ciclo, una vez al día como mucho.
    private func catchUp() {
        let today = ISO8601DateFormatter.string(from: Date(), timeZone: .current,
                                                formatOptions: .withFullDate)
        guard week.isEmpty, !busy, autoRunDay != today else { return }
        autoRunDay = today
        runWeek()
    }

    /// Sin `genre` califica la semana en curso; con él, una semana anterior del historial.
    func rate(_ value: Double, genre: String? = nil) {
        guard let genre = genre ?? week.genre else { return }
        do {
            // "--" porque un rating negativo ("-0.9") se leería como una opción.
            try SondaCLI.run(["rate", "--", genre, String(value)])
            reload()
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Corre el ciclo semanal completo. Tarda: playlists en dos plataformas y el dossier.
    func runWeek() {
        busy = true
        statusLine = "eligiendo género y armando playlists…"
        Task.detached { [weak self] in
            var message: String?
            do {
                _ = try SondaCLI.run(["run-week", "--json"])
            } catch {
                message = error.localizedDescription
            }
            await MainActor.run {
                self?.busy = false
                self?.statusLine = ""
                if let message { self?.error = message }
                self?.reload()
            }
        }
    }

    /// El mapa sólo se calcula al abrirlo: carga el espacio de géneros y tarda un segundo.
    func toggleGraph() {
        showGraph.toggle()
        guard showGraph else { return }
        Task.detached { [weak self] in
            let result = Result { try SondaCLI.decode(TasteGraph.self, ["graph", "--json"]) }
            await MainActor.run { [weak self] in
                switch result {
                case .success(let g): self?.graph = g
                case .failure(let e): self?.error = e.localizedDescription
                }
            }
        }
    }

    func open(_ url: String?) {
        guard let url, let u = URL(string: url) else { return }
        NSWorkspace.shared.open(u)
    }

    func openDossier() {
        guard var path = week.dossier else { return }
        path = (path as NSString).expandingTildeInPath
        NSWorkspace.shared.open(URL(fileURLWithPath: path))
    }

    /// Reproduce el fragmento de 30 s del género con afplay, igual que el cuestionario.
    func togglePreview() {
        if let p = player, p.isRunning {
            p.terminate()
            player = nil
            return
        }
        guard let urlString = week.previewURL, let url = URL(string: urlString) else { return }
        Task.detached { [weak self] in
            guard let data = try? Data(contentsOf: url) else { return }
            let tmp = FileManager.default.temporaryDirectory
                .appendingPathComponent("sonda-preview.mp3")
            try? data.write(to: tmp)
            let task = Process()
            task.executableURL = URL(fileURLWithPath: "/usr/bin/afplay")
            task.arguments = [tmp.path]
            try? task.run()
            await MainActor.run { [weak self] in self?.player = task }
        }
    }

    var isPlaying: Bool { player?.isRunning ?? false }
}
