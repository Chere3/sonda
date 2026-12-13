import SwiftUI

struct ContentView: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(spacing: 0) {
            if store.showGraph {
                GraphView()
            } else if store.week.isEmpty {
                EmptyWeekView()
            } else {
                WeekHeader()
                Divider().opacity(0.5)
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        MetricsRow()
                        PlaylistButtons()
                        RatingRow()
                        if store.history.count > 1 { HistorySection() }
                    }
                    .padding(16)
                }
            }
            Footer()
        }
        .frame(width: 380, height: store.week.isEmpty && !store.showGraph ? 280 : 560)
        .background(.regularMaterial)
        .onAppear { store.reload() }
    }
}

// MARK: - Cabecera

private struct WeekHeader: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("SEMANA DEL \(formatted(store.week.weekStart))")
                    .font(.system(size: 10, weight: .semibold))
                    .tracking(1.1)
                    .foregroundStyle(.secondary)
                Spacer()
                if let r = store.week.rating {
                    Text(r >= 0 ? "+\(String(format: "%.1f", r))" : String(format: "%.1f", r))
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .padding(.horizontal, 7).padding(.vertical, 3)
                        .background(store.accent.opacity(0.22), in: Capsule())
                        .foregroundStyle(store.accent)
                }
            }
            Text(store.week.genre ?? "")
                .font(.system(size: 26, weight: .bold, design: .rounded))
                .foregroundStyle(store.accent)
                .lineLimit(2)
                .minimumScaleFactor(0.7)
                .fixedSize(horizontal: false, vertical: true)

            if let ex = store.week.example, !ex.isEmpty {
                HStack(spacing: 7) {
                    Button(action: store.togglePreview) {
                        Image(systemName: "play.circle.fill")
                            .font(.system(size: 16))
                            .foregroundStyle(store.accent)
                    }
                    .buttonStyle(.plain)
                    .help("Escuchar 30 segundos")
                    Text(ex)
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16)
        .padding(.top, 14)
        .padding(.bottom, 12)
    }

    private func formatted(_ iso: String?) -> String {
        guard let iso, iso.count == 10 else { return "—" }
        let meses = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN",
                     "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
        let parts = iso.split(separator: "-")
        guard parts.count == 3, let m = Int(parts[1]), m >= 1, m <= 12 else { return iso }
        return "\(Int(parts[2]) ?? 0) \(meses[m - 1])"
    }
}

// MARK: - Métricas del modelo

private struct MetricsRow: View {
    @EnvironmentObject var store: Store

    var body: some View {
        if let m = store.week.metrics {
            VStack(alignment: .leading, spacing: 10) {
                SectionLabel("POR QUÉ ESTE")
                HStack(spacing: 10) {
                    Meter(title: "rareza", value: m.rareza ?? 0, tint: store.accent)
                    Meter(title: "novedad", value: m.novedad ?? 0, tint: store.accent)
                    Meter(title: "predicción",
                          value: ((m.prediccion ?? 0) + 1) / 2,
                          label: signed(m.prediccion ?? 0), tint: store.accent)
                }
                if let puente = m.puente, !puente.isEmpty {
                    Text("puente desde \(puente.prefix(2).joined(separator: ", "))")
                        .font(.system(size: 10))
                        .foregroundStyle(.tertiary)
                }
            }
        }
    }

    private func signed(_ v: Double) -> String {
        (v >= 0 ? "+" : "") + String(format: "%.2f", v)
    }
}

private struct Meter: View {
    let title: String
    let value: Double
    var label: String? = nil
    let tint: Color

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(label ?? String(format: "%.2f", value))
                .font(.system(size: 15, weight: .semibold, design: .rounded))
                .monospacedDigit()
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(.quaternary).frame(height: 3)
                    Capsule().fill(tint)
                        .frame(width: max(2, geo.size.width * min(max(value, 0), 1)), height: 3)
                }
            }
            .frame(height: 3)
            Text(title)
                .font(.system(size: 9, weight: .medium))
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

// MARK: - Playlists

private struct PlaylistButtons: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            SectionLabel("ESCUCHAR")
            if let url = store.week.spotifyURL {
                LinkRow(icon: "music.note.list", title: "Spotify", tint: store.accent) {
                    store.open(url)
                }
            }
            if let url = store.week.ytmusicURL {
                LinkRow(icon: "play.rectangle.fill", title: "YouTube Music", tint: store.accent) {
                    store.open(url)
                }
            }
            if store.week.dossier != nil {
                LinkRow(icon: "doc.text", title: "Dossier", tint: store.accent) {
                    store.openDossier()
                }
            }
        }
    }
}

private struct LinkRow: View {
    let icon: String
    let title: String
    let tint: Color
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: 9) {
                Image(systemName: icon).font(.system(size: 12)).foregroundStyle(tint).frame(width: 16)
                Text(title).font(.system(size: 12, weight: .medium))
                Spacer()
                Image(systemName: "arrow.up.right").font(.system(size: 9)).foregroundStyle(.tertiary)
            }
            .padding(.horizontal, 11).padding(.vertical, 9)
            .background(hovering ? tint.opacity(0.13) : Color.primary.opacity(0.05),
                        in: RoundedRectangle(cornerRadius: 8))
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
    }
}

// MARK: - Calificación

private let ratingOptions: [(String, Double)] = [
    ("no", -0.9), ("meh", -0.4), ("neutral", 0.0), ("me gusta", 0.6), ("me encanta", 1.0),
]

private struct RatingRow: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            SectionLabel("CALIFICAR")
            HStack(spacing: 5) {
                ForEach(ratingOptions, id: \.0) { option in
                    RatingChip(label: option.0, value: option.1,
                               selected: store.week.rating == option.1, tint: store.accent) {
                        store.rate(option.1)
                    }
                }
            }
            Text("mueve el modelo entero, no solo este género")
                .font(.system(size: 9))
                .foregroundStyle(.tertiary)
        }
    }
}

private struct RatingChip: View {
    let label: String
    let value: Double
    let selected: Bool
    let tint: Color
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            Text(label)
                .font(.system(size: 10, weight: selected ? .bold : .medium))
                .foregroundStyle(selected ? .white : .primary)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 7)
                .background(selected ? tint : (hovering ? tint.opacity(0.18) : Color.primary.opacity(0.06)),
                            in: RoundedRectangle(cornerRadius: 6))
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
    }
}

// MARK: - Historial

private struct HistorySection: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            SectionLabel("ANTES")
            ForEach(store.history.dropFirst()) { entry in
                HStack {
                    Text(entry.genre).font(.system(size: 11)).lineLimit(1)
                    Spacer()
                    Menu {
                        ForEach(ratingOptions, id: \.0) { option in
                            Button(option.0) { store.rate(option.1, genre: entry.genre) }
                        }
                    } label: {
                        if let r = entry.rating {
                            Text((r >= 0 ? "+" : "") + String(format: "%.1f", r))
                                .font(.system(size: 10, weight: .semibold, design: .rounded))
                                .monospacedDigit()
                                .foregroundStyle(r > 0 ? store.accent : .secondary)
                        } else {
                            Text("calificar").font(.system(size: 9)).foregroundStyle(.tertiary)
                        }
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Calificar este género")
                }
                .padding(.vertical, 1)
            }
        }
    }
}

// MARK: - Estado vacío y pie

private struct EmptyWeekView: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(spacing: 12) {
            Spacer()
            Image(systemName: "dot.radiowaves.left.and.right")
                .font(.system(size: 30, weight: .light))
                .foregroundStyle(.tertiary)
            Text("Esta semana no tiene género")
                .font(.system(size: 13, weight: .medium))
            Text("El agente corre cada viernes a las 9:00,\no puedes lanzarlo ahora.")
                .font(.system(size: 11))
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Spacer()
        }
        .frame(maxWidth: .infinity)
        .padding()
    }
}

private struct Footer: View {
    @EnvironmentObject var store: Store

    var body: some View {
        VStack(spacing: 0) {
            Divider().opacity(0.5)
            if let error = store.error {
                Text(error)
                    .font(.system(size: 10))
                    .foregroundStyle(.red)
                    .lineLimit(2)
                    .padding(.horizontal, 14).padding(.top, 7)
            }
            HStack(spacing: 10) {
                Button(action: store.runWeek) {
                    HStack(spacing: 5) {
                        if store.busy {
                            ProgressView().controlSize(.small).scaleEffect(0.7)
                        } else {
                            Image(systemName: "sparkles").font(.system(size: 10))
                        }
                        Text(store.busy ? "trabajando…" : "nuevo género")
                            .font(.system(size: 11, weight: .medium))
                    }
                }
                .buttonStyle(.borderless)
                .disabled(store.busy)

                Spacer()

                Button(action: store.toggleGraph) {
                    Image(systemName: store.showGraph ? "xmark" : "point.3.connected.trianglepath.dotted")
                        .font(.system(size: 10))
                }
                .buttonStyle(.borderless)
                .help(store.showGraph ? "Volver a la semana" : "Mapa de tu gusto")

                Button { store.reload() } label: {
                    Image(systemName: "arrow.clockwise").font(.system(size: 10))
                }
                .buttonStyle(.borderless)
                .help("Actualizar")

                Button { NSApplication.shared.terminate(nil) } label: {
                    Image(systemName: "power").font(.system(size: 10))
                }
                .buttonStyle(.borderless)
                .help("Salir")
            }
            .padding(.horizontal, 14).padding(.vertical, 9)
        }
    }
}

private struct SectionLabel: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text)
            .font(.system(size: 9, weight: .semibold))
            .tracking(1.0)
            .foregroundStyle(.tertiary)
    }
}
