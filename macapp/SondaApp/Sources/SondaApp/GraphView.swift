import SwiftUI

/// Mapa de los géneros con feedback. La app no calcula nada: posiciones, grupos y fuerzas
/// vienen de `sonda graph --json`.
struct GraphView: View {
    @EnvironmentObject var store: Store
    @State private var hovered: Int?

    private let liked = Color.green, disliked = Color.red
    private let pad: CGFloat = 18

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("MAPA DE TU GUSTO")
                .font(.system(size: 10, weight: .semibold)).tracking(1.1).foregroundStyle(.secondary)
            if store.graph.nodes.isEmpty {
                Spacer()
                HStack { Spacer(); ProgressView().controlSize(.small); Spacer() }
                Spacer()
            } else {
                GeometryReader { geo in
                    let pts = store.graph.nodes.map { point($0, in: geo.size) }
                    ZStack {
                        Canvas { ctx, _ in
                            for link in store.graph.links {
                                var path = Path()
                                path.move(to: pts[link.source])
                                path.addLine(to: pts[link.target])
                                let lit = hovered == nil || hovered == link.source || hovered == link.target
                                let tint = link.feedback >= 0 ? liked : disliked
                                ctx.stroke(path, with: .color(tint.opacity(lit ? 0.15 + 0.7 * link.strength : 0.05)),
                                           lineWidth: 0.5 + 3 * link.strength)
                            }
                            for (i, node) in store.graph.nodes.enumerated() {
                                let r = 3 + 5 * abs(node.feedback)
                                let rect = CGRect(x: pts[i].x - r, y: pts[i].y - r, width: 2 * r, height: 2 * r)
                                ctx.fill(Path(ellipseIn: rect), with: .color(color(node)))
                                ctx.stroke(Path(ellipseIn: rect.insetBy(dx: -1.5, dy: -1.5)),
                                           with: .color(clusterColor(node.cluster)),
                                           style: StrokeStyle(lineWidth: 1.2, dash: node.explicit ? [] : [2, 2]))
                            }
                        }
                        if let h = hovered {
                            let node = store.graph.nodes[h]
                            Text("\(node.name)  \(node.feedback >= 0 ? "+" : "")\(String(format: "%.1f", node.feedback))")
                                .font(.system(size: 10, weight: .medium))
                                .padding(.horizontal, 6).padding(.vertical, 3)
                                .background(.thickMaterial, in: Capsule())
                                .position(x: min(max(pts[h].x, 70), geo.size.width - 70), y: max(pts[h].y - 16, 8))
                        }
                    }
                    .contentShape(Rectangle())
                    .onContinuousHover { phase in
                        guard case .active(let p) = phase else { hovered = nil; return }
                        let nearest = pts.indices.min { dist(pts[$0], p) < dist(pts[$1], p) }
                        hovered = nearest.flatMap { dist(pts[$0], p) < 14 ? $0 : nil }
                    }
                }
                Text("verde: te gusta · rojo: no · grosor: parecido × fuerza de tu feedback · punteado: sólo historial")
                    .font(.system(size: 9)).foregroundStyle(.tertiary)
            }
        }
        .padding(16)
        .frame(maxHeight: .infinity)
    }

    private func point(_ n: GraphNode, in size: CGSize) -> CGPoint {
        CGPoint(x: pad + n.x * (size.width - 2 * pad), y: pad + n.y * (size.height - 2 * pad))
    }

    private func dist(_ a: CGPoint, _ b: CGPoint) -> CGFloat { hypot(a.x - b.x, a.y - b.y) }

    private func color(_ n: GraphNode) -> Color {
        guard n.color.count == 3 else { return .gray }
        return Color(.sRGB, red: Double(n.color[0]) / 255, green: Double(n.color[1]) / 255,
                     blue: Double(n.color[2]) / 255)
    }

    private func clusterColor(_ c: Int) -> Color {
        Color(hue: Double(c) * 0.618_034.truncatingRemainder(dividingBy: 1), saturation: 0.55, brightness: 0.9)
    }
}
