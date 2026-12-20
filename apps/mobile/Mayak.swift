import SwiftUI
import Foundation

private let navy = Color(red: 0.08, green: 0.15, blue: 0.22)
private let teal = Color(red: 0.07, green: 0.43, blue: 0.39)
private let paper = Color(red: 0.96, green: 0.96, blue: 0.93)
struct Space: Decodable, Identifiable {
    let id: String; let name: String; let capacity: Int
    let price: Double; let tags: [String]; let available: Bool
}
struct SpacesResponse: Decodable { let spaces: [Space] }
struct ToolStep: Decodable { let name: String; let status: String; let detail: String }
struct Source: Decodable { let title: String; let quote: String }
struct PendingAction: Decodable { let id: String; let label: String; let spaceId: String }
struct ChatResponse: Decodable {
    let answer: String; let tools: [ToolStep]; let sources: [Source]
    let pendingAction: PendingAction?; let mode: String
}
struct ConfirmResponse: Decodable { let answer: String }
struct Message: Identifiable { let id = UUID(); let text: String; let user: Bool }

@MainActor final class BookingModel: ObservableObject {
    @Published var spaces: [Space] = []
    @Published var messages = [Message(text: "Здравствуйте! Я помогу найти место для вашей команды. Сколько вас и что важно для встречи?", user: false)]
    @Published var pending: PendingAction?
    @Published var tools: [ToolStep] = []
    @Published var sources: [Source] = []
    @Published var loading = false
    @Published var loadingSpaces = false
    @Published var error: String?
    @Published var mode = "demo"
    @Published var endpoint = UserDefaults.standard.string(forKey: "apiURL") ?? "http://localhost:8131"
    private let sessionID = UUID().uuidString
    func request<T: Decodable>(_ path: String, body: [String: String]? = nil) async throws -> T {
        guard let base = URL(string: endpoint), ["http", "https"].contains(base.scheme ?? ""),
              base.host != nil, let url = URL(string: path, relativeTo: base) else {
            throw NSError(domain: "Маяк", code: 0, userInfo: [NSLocalizedDescriptionKey: "Укажите адрес API, например http://localhost:8131."])
        }
        var request = URLRequest(url: url, timeoutInterval: 25)
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
            let detail = (json?["error"] as? String) ?? (json?["message"] as? String) ?? "Попробуйте ещё раз."
            throw NSError(domain: "Маяк", code: status, userInfo: [NSLocalizedDescriptionKey: "Сервер (\(status)): \(detail)"])
        }
        return try JSONDecoder().decode(T.self, from: data)
    }
    func showError(_ failure: Error) {
        if let urlError = failure as? URLError {
            error = "Не удалось связаться с API. Проверьте адрес \(endpoint) и запуск сервера. \(urlError.localizedDescription)"
        } else if failure is DecodingError {
            error = "Ответ API не соответствует контракту. Проверьте версию сервера."
        } else { error = failure.localizedDescription }
    }
    func loadSpaces() async {
        loadingSpaces = true
        defer { loadingSpaces = false }
        do {
            let result: SpacesResponse = try await request("/api/spaces")
            spaces = result.spaces
        } catch { showError(error) }
    }
    func send(_ text: String) async {
        guard !loading, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        loading = true; error = nil; pending = nil; tools = []; sources = []
        messages.append(Message(text: text, user: true))
        defer { loading = false }
        do {
            let result: ChatResponse = try await request("/api/chat", body: ["message": text, "client": "mobile", "sessionId": sessionID])
            messages.append(Message(text: result.answer, user: false))
            pending = result.pendingAction; tools = result.tools; sources = result.sources; mode = result.mode
        } catch { showError(error) }
    }
    func confirm() async {
        guard let action = pending, !loading else { return }
        loading = true; error = nil
        defer { loading = false }
        do {
            let result: ConfirmResponse = try await request("/api/confirm", body: ["actionId": action.id, "sessionId": sessionID])
            pending = nil
            messages.append(Message(text: result.answer, user: false))
            await loadSpaces()
        } catch { showError(error) }
    }
}
@main struct MayakApp: App {
    var body: some Scene { WindowGroup { HomeView().preferredColorScheme(.light) } }
}
struct HomeView: View {
    @StateObject private var model = BookingModel()
    @State private var chat = false
    @State private var settings = false
    @State private var draft = ""
    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Image(systemName: "light.beacon.max.fill").font(.title2).foregroundStyle(Color(red: 0.51, green: 0.84, blue: 0.73))
                Text("маяк").font(.system(size: 28, weight: .semibold, design: .rounded))
                Spacer()
                Text(model.mode == "live" ? "LIVE" : "DEMO").font(.system(size: 10, weight: .bold)).tracking(1.5)
                    .padding(.horizontal, 10).padding(.vertical, 6).background(.white.opacity(0.12), in: Capsule())
                Button { settings = true } label: { Image(systemName: "slider.horizontal.3").padding(8) }.accessibilityLabel("Настройки API")
            }.foregroundStyle(.white).padding(.horizontal, 24).padding(.top, 14).padding(.bottom, 22).background(navy)
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 22) {
                        if chat { chatContent } else { spacesContent }
                        Color.clear.frame(height: 1).id("bottom")
                    }.padding(24)
                }.background(paper)
                .onChange(of: model.messages.count) { _, _ in
                    if chat { proxy.scrollTo("bottom", anchor: .bottom) }
                }
            }
            if chat { composer }
            HStack {
                tab("Пространства", icon: "square.grid.2x2", selected: !chat) { chat = false }
                Spacer()
                tab("AI-ассистент", icon: "sparkles", selected: chat) { chat = true }
            }.padding(.horizontal, 32).padding(.vertical, 13).background(.white)
        }.tint(teal)
        .task { await model.loadSpaces() }
        .alert("Нужна проверка соединения", isPresented: Binding(get: { model.error != nil }, set: { if !$0 { model.error = nil } })) {
            Button("Понятно") { model.error = nil }
        } message: { Text(model.error ?? "") }
        .sheet(isPresented: $settings) {
            NavigationStack {
                Form {
                    Section("Адрес сервера") {
                        TextField("http://localhost:8131", text: $model.endpoint).textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                        Text("В симуляторе localhost — ваш Mac. Ключи моделей хранятся только на сервере.").font(.footnote)
                    }
                    Section { Text("Сборка для iOS Simulator. DEMO — детерминированный ответ, не живая модель.").font(.footnote) }
                }.navigationTitle("Подключение").toolbar {
                    Button("Готово") {
                        UserDefaults.standard.set(model.endpoint, forKey: "apiURL")
                        settings = false
                        Task { await model.loadSpaces() }
                    }
                }
            }.presentationDetents([.medium, .large])
        }
    }
    private var spacesContent: some View {
        VStack(alignment: .leading, spacing: 22) {
            Text("ПРОСТРАНСТВО ДЛЯ ВАШИХ ИДЕЙ").font(.system(size: 10, weight: .bold)).tracking(2).foregroundStyle(teal)
            Text("Хорошая встреча\nначинается здесь.").font(.system(size: 34, weight: .medium, design: .serif)).tracking(-1).foregroundStyle(navy)
            Label("Москва · офис на набережной", systemImage: "location").font(.system(size: 12)).foregroundStyle(.secondary)
            floorPlan
            HStack {
                Text("Переговорные").font(.system(size: 22, weight: .semibold)).foregroundStyle(navy)
                Spacer()
                if model.loadingSpaces { ProgressView() } else {
                    Text("\(model.spaces.count) пространства").font(.caption).foregroundStyle(.secondary)
                }
            }
            if model.spaces.isEmpty && !model.loadingSpaces {
                Button("Загрузить пространства", systemImage: "arrow.clockwise") { Task { await model.loadSpaces() } }
            }
            ForEach(Array(model.spaces.enumerated()), id: \.element.id) { index, space in
                Button {
                    chat = true
                    Task { await model.send("Расскажи о переговорной «\(space.name)» и предложи бронирование для \(space.capacity) человек завтра в 14:00.") }
                } label: {
                    HStack(spacing: 14) {
                        ZStack {
                            RoundedRectangle(cornerRadius: 14).fill(teal.opacity(0.09))
                            Image(systemName: ["sun.max", "water.waves", "leaf"][index % 3]).font(.title2).foregroundStyle(teal)
                        }.frame(width: 56, height: 64)
                        VStack(alignment: .leading, spacing: 5) {
                            Text(space.name).font(.system(size: 18, weight: .semibold)).foregroundStyle(navy)
                            Text("До \(space.capacity) человек · \(Int(space.price)) ₽/час").font(.system(size: 12)).foregroundStyle(.secondary)
                            Text(space.tags.prefix(2).joined(separator: " · ")).font(.system(size: 10)).foregroundStyle(teal)
                        }
                        Spacer(minLength: 0)
                        Circle().fill(space.available ? teal : .orange).frame(width: 7, height: 7)
                        Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                    }.padding(14).background(.white, in: RoundedRectangle(cornerRadius: 19))
                }.buttonStyle(.plain)
            }
            Button { chat = true } label: {
                HStack { Image(systemName: "sparkles"); Text("Подобрать с ассистентом"); Spacer(); Image(systemName: "arrow.up.right") }
                    .font(.system(size: 15, weight: .medium)).foregroundStyle(.white).padding(19).background(navy, in: RoundedRectangle(cornerRadius: 16))
            }
        }
    }
    private var floorPlan: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("ВАШ ОФИС, БЕЗ СУЕТЫ").font(.system(size: 9, weight: .bold)).tracking(1.5)
                Spacer()
                Text("2 этаж").font(.system(size: 10))
            }.foregroundStyle(.white.opacity(0.65))
            HStack(spacing: 9) {
                ForEach(Array(model.spaces.prefix(3).enumerated()), id: \.offset) { _, space in
                    VStack(spacing: 8) {
                        Image(systemName: "table.furniture").font(.system(size: 27, weight: .ultraLight))
                        Text(space.name).font(.system(size: 10, weight: .medium)).lineLimit(1)
                        Text(space.available ? "Свободна" : "Занята").font(.system(size: 8))
                    }.frame(maxWidth: .infinity).padding(.vertical, 16)
                        .background(teal.opacity(space.available ? 0.9 : 0.3), in: RoundedRectangle(cornerRadius: 10))
                        .overlay(RoundedRectangle(cornerRadius: 10).stroke(.white.opacity(0.22)))
                }
            }.foregroundStyle(.white)
            Text("Схема помещений · доступность из API").font(.system(size: 9)).foregroundStyle(.white.opacity(0.6))
        }.padding(18).background(navy, in: RoundedRectangle(cornerRadius: 22))
    }
    private var chatContent: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("Меньше поиска.\nБольше встречи.").font(.system(size: 32, weight: .medium, design: .serif)).foregroundStyle(navy)
            Label(model.mode == "live" ? "Ответы модели · данные вашего офиса" : "Демо-ассистент · данные вашего офиса", systemImage: "sparkles").font(.system(size: 11)).foregroundStyle(teal)
            ForEach(model.messages) { message in
                HStack {
                    if message.user { Spacer(minLength: 28) }
                    Text(message.text).font(.system(size: 15)).lineSpacing(5).padding(17)
                        .foregroundStyle(message.user ? .white : navy)
                        .background(message.user ? navy : .white, in: RoundedRectangle(cornerRadius: 19))
                    if !message.user { Spacer(minLength: 8) }
                }
            }
            if model.messages.count == 1 {
                Button("На 6 человек с экраном") {
                    Task { await model.send("Нужна переговорная на 6 человек с экраном завтра в 14:00 на час. Что посоветуешь?") }
                }.font(.system(size: 13)).padding(13).background(teal.opacity(0.09), in: Capsule())
            }
            if model.loading { HStack { ProgressView(); Text("Проверяю пространства…").font(.caption).foregroundStyle(.secondary) } }
            if !model.tools.isEmpty {
                VStack(alignment: .leading, spacing: 9) {
                    Text("ПРОЗРАЧНЫЙ ПРОЦЕСС").font(.system(size: 9, weight: .bold)).tracking(1)
                    ForEach(Array(model.tools.enumerated()), id: \.offset) { _, step in
                        Label("\(step.name): \(step.detail)", systemImage: ["success", "ok", "completed"].contains(step.status) ? "checkmark.circle" : "info.circle").font(.system(size: 11))
                    }
                }.foregroundStyle(teal).padding(16).background(teal.opacity(0.07), in: RoundedRectangle(cornerRadius: 14))
            }
            if let action = model.pending {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Требуется ваше подтверждение").font(.system(size: 15, weight: .semibold))
                    Text("Бронь появится только после нажатия кнопки.").font(.caption).foregroundStyle(.secondary)
                    Button(action.label) { Task { await model.confirm() } }
                        .font(.system(size: 14, weight: .semibold)).foregroundStyle(.white).padding(15)
                        .frame(maxWidth: .infinity).background(teal, in: RoundedRectangle(cornerRadius: 12)).disabled(model.loading)
                }.padding(18).background(.white, in: RoundedRectangle(cornerRadius: 18))
            }
            ForEach(Array(model.sources.enumerated()), id: \.offset) { _, source in
                VStack(alignment: .leading, spacing: 5) {
                    Label(source.title, systemImage: "doc.text").font(.system(size: 11, weight: .medium))
                    Text(source.quote).font(.system(size: 10)).foregroundStyle(.secondary)
                }
            }
        }
    }
    private var composer: some View {
        HStack(spacing: 12) {
            TextField("Что нужно для встречи?", text: $draft, axis: .vertical).font(.system(size: 14)).lineLimit(1...4)
            Button {
                let text = draft; draft = ""
                Task { await model.send(text) }
            } label: { Image(systemName: "arrow.up").font(.system(size: 16, weight: .semibold)).foregroundStyle(.white).frame(width: 38, height: 38).background(teal, in: Circle()) }
                .disabled(model.loading || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                .accessibilityLabel("Отправить сообщение")
        }.padding(14).background(.white)
    }
    private func tab(_ title: String, icon: String, selected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(spacing: 5) { Image(systemName: icon).font(.system(size: 19)); Text(title).font(.system(size: 10, weight: selected ? .semibold : .regular)) }
                .foregroundStyle(selected ? teal : Color.secondary)
        }
    }
}
