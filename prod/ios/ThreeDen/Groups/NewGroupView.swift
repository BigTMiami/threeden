import PhotosUI
import SwiftUI

/// Groups tab → + → New group: a name, a description, a cover photo if you
/// like (Cycle 17), private or public.
/// It's invite only, like every new group on the web; that can be changed
/// in the web app's Group settings.
struct NewGroupSheet: View {
    @State private var model: NewGroupModel
    let covers: CoverModel?
    let onCreated: (Space) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var picked: PhotosPickerItem?
    @State private var preview: UIImage?

    init(api: EventsAPI, covers: CoverModel? = nil, onError: @escaping @MainActor (APIError) -> Void,
         onCreated: @escaping (Space) -> Void) {
        _model = State(initialValue: NewGroupModel(api: api, onError: onError))
        self.covers = covers
        self.onCreated = onCreated
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Group name", text: $model.name)
                    TextField("What it’s for (optional)", text: $model.description, axis: .vertical)
                        .lineLimit(2...5)
                }
                Section {
                    if let preview {
                        Image(uiImage: preview)
                            .resizable()
                            .scaledToFill()
                            .frame(height: 110)
                            .frame(maxWidth: .infinity)
                            .clipped()
                            .listRowInsets(EdgeInsets())
                            .accessibilityLabel("The cover photo")
                    }
                    let pickText = preview == nil ? "Add a cover photo" : "Choose another photo"
                    PhotosPicker(selection: $picked, matching: .images) {
                        Label(pickText, systemImage: "photo")
                    }
                    if preview != nil {
                        Button("Remove the photo", role: .destructive) {
                            picked = nil
                            preview = nil
                            model.coverPhoto = nil
                        }
                    }
                } header: {
                    Text("Cover (optional)")
                } footer: {
                    Text("The wide picture across the top of the group’s page.")
                }
                Section {
                    Picker("Who can see it", selection: $model.visibility) {
                        Text("Private").tag(SpaceVisibility._private)
                        Text("Public").tag(SpaceVisibility._public)
                    }
                    .pickerStyle(.segmented)
                } footer: {
                    Text(model.visibility == ._private
                         ? "Only members can see it or find it. People join with its invite link."
                         : "Anyone can find it and see its public events. People still join with its invite link.")
                }
                if let error = model.error {
                    Section { Text(error).foregroundStyle(.red) }
                }
            }
            .navigationTitle("New group")
            .navigationBarTitleDisplayMode(.inline)
            .disabled(model.working)
            .overlay { if model.working { ProgressView() } }
            .onChange(of: picked) { _, item in
                guard let item else { return }
                Task {
                    guard let data = try? await item.loadTransferable(type: Data.self), let image = UIImage(data: data) else { return }
                    model.coverPhoto = data
                    preview = image
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Create") {
                        Task {
                            if let space = await model.create(covers: covers) {
                                dismiss()
                                onCreated(space)
                            }
                        }
                    }
                    .disabled(!model.canCreate)
                }
            }
        }
    }
}

/// Groups tab → + → Join with a link (or a threeden://join/… link opened on
/// the phone): what the invite is for, then Join.
struct JoinSheet: View {
    @State private var model: JoinModel
    let onJoined: (Space) -> Void
    @Environment(\.dismiss) private var dismiss

    init(code: String?, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void, onJoined: @escaping (Space) -> Void) {
        _model = State(initialValue: JoinModel(code: code, api: api, onError: onError))
        self.onJoined = onJoined
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Invite link or code", text: $model.text)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .onSubmit { Task { await model.look() } }
                    PasteButton(payloadType: String.self) { strings in
                        guard let text = strings.first else { return }
                        Task { @MainActor in
                            model.text = text
                            await model.look()
                        }
                    }
                } footer: {
                    Text("Paste the link someone sent you. It ends in #join- and a code.")
                }

                if let preview = model.preview {
                    Section {
                        VStack(alignment: .leading, spacing: 4) {
                            if let by = preview.invitedBy {
                                Text("\(by.name) invited you to join").font(.caption).foregroundStyle(.secondary)
                            }
                            Text(preview.space.name).font(.title3.bold())
                            Text("\(preview.space.visibility == ._public ? "Public" : "Private") group · \(preview.memberCount == 1 ? "1 member" : "\(preview.memberCount) members")")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                            if !preview.description.isEmpty {
                                Text(preview.description).padding(.top, 4)
                            }
                        }
                        .padding(.vertical, 4)
                        if preview.role != nil {
                            Label("You’re in this group already.", systemImage: "checkmark.circle")
                        } else {
                            Button("Join \(preview.space.name)") {
                                Task {
                                    if let space = await model.join() {
                                        dismiss()
                                        onJoined(space)
                                    }
                                }
                            }
                            .bold()
                        }
                    }
                }
                if let error = model.error {
                    Section { Text(error).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Join a group")
            .navigationBarTitleDisplayMode(.inline)
            .disabled(model.working)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Look up") { Task { await model.look() } }
                        .disabled(model.text.isEmpty || model.preview != nil)
                }
            }
            .task { if model.code != nil && model.preview == nil { await model.look() } }
        }
    }
}
