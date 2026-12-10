import SwiftUI

/// A group's task lists (from the Tasks button on its page):
///
///     Tasks                                        +
///     Chores                          2 of 5 done ›
///     Shopping                        0 of 3 done ›
///
/// + makes a list, for those who may (`editHomepage`).
struct GroupTaskListsScreen: View {
    let space: Space
    let meID: String
    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    @State private var lists: [TaskList] = []
    @State private var loaded = false
    @State private var error: String?
    @State private var naming = false
    @State private var newName = ""

    var body: some View {
        List {
            if let error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            ForEach(lists, id: \.id) { list in
                NavigationLink {
                    TaskListScreen(list: list, meID: meID, api: api, onError: onError)
                } label: {
                    LabeledContent(list.name, value: "\(list.tasks.filter(\.done).count) of \(list.tasks.count) done")
                }
            }
        }
        .overlay {
            if loaded && lists.isEmpty && error == nil {
                ContentUnavailableView(
                    "No lists yet", systemImage: "checklist",
                    description: Text((space.allowed.editHomepage ?? false)
                        ? "Make one with +. Everyone in \(space.name) can add to it."
                        : "Lists made for \(space.name) show up here."))
            }
        }
        .navigationTitle("Tasks")
        .toolbar {
            if (space.allowed.editHomepage ?? false) {
                ToolbarItem(placement: .primaryAction) {
                    Button { naming = true } label: { Label("New list", systemImage: "plus") }
                }
            }
        }
        .alert("New list", isPresented: $naming) {
            TextField("Name", text: $newName)
            Button("Make it") { Task { await make() } }
            Button("Cancel", role: .cancel) { newName = "" }
        }
        .task { await load() }
        .refreshable { await load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveTasksChanged)) { note in
            if (note.object as? String) == space.id { Task { await load() } }
        }
    }

    private func load() async {
        do {
            lists = try await api.taskLists(in: space.id)
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
        loaded = true
    }

    private func make() async {
        let name = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        newName = ""
        guard !name.isEmpty else { return }
        do {
            lists.append(try await api.createTaskList(named: name, in: space.id))
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
    }
}

/// One list: open tasks, then done ones. Tick a task's circle to tick it
/// off; tap it to open it; swipe to delete (with Undo). The box at the top
/// adds one.
struct TaskListScreen: View {
    @State private var model: TaskListModel
    @State private var newText = ""
    @State private var showDone = false

    init(list: TaskList, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void) {
        _model = State(initialValue: TaskListModel(list: list, api: api, meID: meID, onError: onError))
    }

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            Section {
                HStack {
                    TextField("Add a task", text: $newText)
                        .submitLabel(.done)
                        .onSubmit { addNow() }
                    if !newText.isEmpty {
                        Button("Add") { addNow() }.buttonStyle(.borderless)
                    }
                }
                ForEach(model.open, id: \.id) { task in row(task) }
            }
            if !model.done.isEmpty {
                Section {
                    if showDone {
                        ForEach(model.done, id: \.id) { task in row(task) }
                    }
                } header: {
                    Button(showDone ? "Hide done (\(model.done.count))" : "Show done (\(model.done.count))") {
                        showDone.toggle()
                    }
                    .font(.footnote)
                }
            }
        }
        .navigationTitle(model.name)
        .safeAreaInset(edge: .bottom) {
            if let deleted = model.deleted {
                HStack {
                    Text("Deleted “\(deleted.text)”").lineLimit(1)
                    Spacer()
                    Button("Undo") { Task { await model.undoDelete() } }.bold()
                }
                .padding()
                .background(.thinMaterial, in: RoundedRectangle(cornerRadius: 12))
                .padding(.horizontal)
            }
        }
        .task { await model.loadMembers() }
        .refreshable { await model.reload() }
        .onReceive(NotificationCenter.default.publisher(for: .liveTaskListChanged)) { note in
            if (note.object as? String) == model.list.id { Task { await model.reload() } }
        }
    }

    private func addNow() {
        let text = newText
        newText = ""
        Task { await model.add(text) }
    }

    private func row(_ task: TaskItem) -> some View {
        TaskRow(task: task, meID: model.meID) {
            Task { await model.toggle(task) }
        }
        // A link to the screen itself, not a value: a value link here (inside
        // the Groups tab's path) rebuilt the stack and showed the list again.
        .background(NavigationLink { TaskScreen(taskID: task.id, model: model) } label: { EmptyView() }.opacity(0))
        .swipeActions {
            Button("Delete", role: .destructive) { Task { await model.delete(task) } }
        }
    }
}

/// ◯ Fix the porch light
///   Due Fri, Dec 12 · Leo · ↻          (asked: "Maya asked you")
struct TaskRow: View {
    let task: TaskItem
    let meID: String
    var list: String?
    /// The group's small picture, where tasks from several groups show (Cycle 18).
    var picture: Picture?
    let onTick: () -> Void

    /// Which small picture: the group's, or yours for your own list.
    struct Picture {
        let space: SpaceBrief?
        static func from(_ space: SpaceBrief?) -> Picture { Picture(space: space) }
    }

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Button(action: onTick) {
                Image(systemName: task.done ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(task.done ? Color.green : Color.secondary)
            }
            .buttonStyle(.borderless)
            .accessibilityLabel(task.done ? "Done; tick to undo" : "Tick off")
            if let picture {
                MiniPicture(space: picture.space)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(task.text)
                    .strikethrough(task.done)
                    .foregroundStyle(task.done ? .secondary : .primary)
                let details = [list ?? "", task.dueText, task.peopleText, task._repeat == ._empty_ ? "" : "↻"]
                    .filter { !$0.isEmpty }
                if !details.isEmpty {
                    Text(details.joined(separator: " · "))
                        .font(.caption)
                        .foregroundStyle(task.dueText.hasPrefix("Overdue") ? .red : .secondary)
                }
                if let who = task.askedBy(meID) {
                    Text("\(who) asked you").font(.caption).foregroundStyle(Color.threeDenAccent)
                }
            }
            Spacer(minLength: 0)
            if task.priority == .high {
                Image(systemName: "exclamationmark").foregroundStyle(.orange).accessibilityLabel("High priority")
            }
        }
        .contentShape(Rectangle())
    }
}

/// One task: everything about it, editable; Save sends what changed.
/// If you were asked to do it, a bar at the top asks Yes or No.
struct TaskScreen: View {
    let taskID: String
    let model: TaskListModel

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TaskDraft?
    @State private var newSubtask = ""
    @State private var clash: TaskItem?

    var body: some View {
        Group {
            if let task = model.task(taskID), let binding = Binding($draft) {
                form(task, binding)
            } else if model.task(taskID) == nil {
                ContentUnavailableView("This task is gone", systemImage: "questionmark.circle",
                                       description: Text("It may have been deleted."))
            } else {
                ProgressView()
            }
        }
        .navigationTitle("Task")
        .navigationBarTitleDisplayMode(.inline)
        .task { await model.loadMembers() }
        .onAppear { if draft == nil, let task = model.task(taskID) { draft = TaskDraft(task) } }
        .alert("Someone changed this task", isPresented: Binding(get: { clash != nil }, set: { if !$0 { clash = nil } })) {
            Button("Use theirs") {
                if let clash { draft = TaskDraft(clash) }
                clash = nil
            }
            Button("Keep mine") {
                // Save yours on top of theirs.
                Task {
                    if let theirs = clash, let mine = draft {
                        clash = await model.save(mine, from: theirs)
                        if clash == nil { dismiss() }
                    }
                }
            }
        } message: {
            Text("\(clash?.updatedBy?.name ?? "Someone") changed it while you were editing.")
        }
    }

    private func form(_ task: TaskItem, _ draft: Binding<TaskDraft>) -> some View {
        Form {
            if let who = task.askedBy(model.meID) {
                Section {
                    Text("\(who) asked you to do this.")
                    HStack {
                        Button("Yes, I’ll do it") { Task { await model.answer(task, yes: true) } }
                            .buttonStyle(.borderedProminent)
                        Button("No") { Task { await model.answer(task, yes: false); dismiss() } }
                            .buttonStyle(.bordered)
                    }
                }
            }
            Section {
                TextField("What needs doing", text: draft.text, axis: .vertical)
                Toggle("Done", isOn: Binding(get: { task.done }, set: { _ in Task { await model.toggle(task) } }))
            }
            Section {
                Toggle("Due date", isOn: Binding(
                    get: { draft.wrappedValue.due != nil },
                    set: { draft.wrappedValue.due = $0 ? (draft.wrappedValue.due ?? .now) : nil }))
                if let due = draft.wrappedValue.due {
                    DatePicker("Due", selection: Binding(get: { due }, set: { draft.wrappedValue.due = $0 }),
                               displayedComponents: .date)
                    Picker("Remind me", selection: Binding(
                        get: { task.myReminder },
                        set: { lead in Task { await model.remind(task, lead) } })) {
                        Text("Off").tag(ReminderLead?.none)
                        Text("The evening before (6 pm)").tag(ReminderLead?.some(.evening))
                        Text("The morning it’s due (9 am)").tag(ReminderLead?.some(.morning))
                    }
                }
                Picker("Repeats", selection: draft.repeats) {
                    Text("Doesn’t repeat").tag(TaskRepeat._empty_)
                    Text("Every day").tag(TaskRepeat.daily)
                    Text("Every week").tag(TaskRepeat.weekly)
                    Text("Every month").tag(TaskRepeat.monthly)
                }
                Picker("Priority", selection: draft.priority) {
                    Text("None").tag(TaskPriority._empty_)
                    Text("High").tag(TaskPriority.high)
                    Text("Medium").tag(TaskPriority.medium)
                    Text("Low").tag(TaskPriority.low)
                }
            }
            if model.spaceID != nil {
                Section("Who’s doing it") {
                    ForEach(model.members, id: \.id) { person in
                        let id = person.id.lowercased()
                        Toggle(person.name, isOn: Binding(
                            get: { draft.wrappedValue.people.contains(id) },
                            set: { on in
                                if on { draft.wrappedValue.people.append(id) } else { draft.wrappedValue.people.removeAll { $0 == id } }
                            }))
                    }
                    if task.place(of: model.meID) == .off {
                        Button("I’ll take it") { Task { await model.answer(task, yes: true) } }
                    } else {
                        Button("Leave it", role: .destructive) { Task { await model.answer(task, yes: false) } }
                    }
                }
            }
            Section("Subtasks") {
                ForEach(Array(draft.wrappedValue.subtasks.enumerated()), id: \.element.id) { index, _ in
                    Toggle(isOn: Binding(
                        get: { draft.wrappedValue.subtasks[index].done ?? false },
                        set: { draft.wrappedValue.subtasks[index].done = $0 })) {
                        TextField("Subtask", text: draft.subtasks[index].text)
                    }
                        .toggleStyle(CheckboxStyle())
                }
                .onDelete { draft.wrappedValue.subtasks.remove(atOffsets: $0) }
                TextField("Add a subtask", text: $newSubtask)
                    .onSubmit {
                        let text = newSubtask.trimmingCharacters(in: .whitespacesAndNewlines)
                        newSubtask = ""
                        guard !text.isEmpty else { return }
                        draft.wrappedValue.subtasks.append(Subtask(id: UUID().uuidString, text: text, done: false))
                    }
            }
            Section("Notes") {
                TextField("Notes", text: draft.notes, axis: .vertical).lineLimit(3...)
            }
            if let by = task.createdBy {
                Section {
                    Text("Added by \(by.name) · \(task.createdAt.formatted(date: .abbreviated, time: .omitted))")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
        }
        .toolbar {
            ToolbarItem(placement: .confirmationAction) {
                Button("Save") {
                    Task {
                        clash = await model.save(draft.wrappedValue, from: task)
                        if clash == nil { dismiss() }
                    }
                }
                .disabled(draft.wrappedValue == TaskDraft(task)
                          || draft.wrappedValue.text.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
    }
}

/// ☐ / ☑ in front of a subtask.
private struct CheckboxStyle: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack {
            Button { configuration.isOn.toggle() } label: {
                Image(systemName: configuration.isOn ? "checkmark.square.fill" : "square")
            }
            .buttonStyle(.borderless)
            configuration.label
        }
    }
}

/// Your own list, from the Me tab: loads it, then shows it.
struct MyTasksScreen: View {
    let meID: String
    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void
    @State private var list: TaskList?
    @State private var problem: String?

    var body: some View {
        Group {
            if let list {
                TaskListScreen(list: list, meID: meID, api: api, onError: onError)
            } else if let problem {
                ContentUnavailableView("Can’t load your list", systemImage: "exclamationmark.circle", description: Text(problem))
            } else {
                ProgressView()
            }
        }
        .task {
            do throws(APIError) { list = try await api.myTaskList() } catch {
                onError(error)
                problem = error.localizedDescription
            }
        }
    }
}

extension Notification.Name {
    /// A live message said a group's lists changed (`object`: the group's id).
    static let liveTasksChanged = Notification.Name("ThreeDen.liveTasksChanged")
    /// A live message said this list changed (`object`: the list's id).
    static let liveTaskListChanged = Notification.Name("ThreeDen.liveTaskListChanged")
}
