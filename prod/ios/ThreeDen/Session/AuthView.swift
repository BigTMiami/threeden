import SwiftUI

/// Sign in, or create an account. Matches the web's sign-in screen.
///
/// Create account has an invite link section (Cycle 8): paste a group's
/// link, or open a threeden://join/… link while signed out, and the new
/// account joins that group as it's made. When the server's sign-up is
/// invite-only, the link is required, and the section says so.
struct AuthView: View {
    enum Mode: String, CaseIterable, Identifiable {
        case signIn = "Sign in"
        case signUp = "Create account"
        var id: Self { self }
    }

    let session: SessionModel
    @State private var invite: JoinModel
    @State private var mode: Mode = .signIn
    @State private var name = ""
    @State private var username = ""
    @State private var email = ""
    @State private var login = ""
    @State private var password = ""
    @State private var error: String?
    @State private var isSending = false

    init(session: SessionModel, events: EventsAPI) {
        self.session = session
        _invite = State(initialValue: JoinModel(api: events))
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("", selection: $mode) {
                        ForEach(Mode.allCases) { Text($0.rawValue).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                } footer: {
                    Text("Groups, homepages, and shared tools for the people you organize with.")
                }

                switch mode {
                case .signIn:
                    signInFields
                    if let preview = invite.preview {
                        Section {
                            Label("Sign in, then join \(preview.space.name).", systemImage: "person.badge.plus")
                                .foregroundStyle(.secondary)
                        }
                    }
                case .signUp:
                    inviteSection
                    if !needsInvite { signUpFields }
                }

                if mode == .signIn || !needsInvite {
                    Section {
                        Button(action: send) {
                            HStack {
                                Text(buttonTitle)
                                if isSending {
                                    Spacer()
                                    ProgressView()
                                }
                            }
                        }
                        .disabled(isSending || !canSend)
                    } footer: {
                        if let error {
                            Text(error).foregroundStyle(.red)
                        }
                    }
                }

                Section {
                } footer: {
                    Text(AppConfig.versionText)
                        .frame(maxWidth: .infinity)
                }
            }
            .navigationTitle(mode == .signIn ? "Sign in to 3den" : "Join 3den")
            .onChange(of: mode) { error = nil }
            .task { await session.checkSignUp() }
            .onOpenURL { url in
                // A group's link, opened while signed out: make an account with it.
                guard let code = InviteLink.code(from: url.absoluteString) else { return }
                mode = .signUp
                invite.text = code
                Task { await invite.look() }
            }
        }
    }

    // MARK: The invite link

    /// Invite-only and no group yet: only the invite section shows.
    private var needsInvite: Bool { session.inviteOnly && invite.preview == nil }

    @ViewBuilder
    private var inviteSection: some View {
        if let preview = invite.preview {
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    if let by = preview.invitedBy {
                        Text("\(by.name) invited you to join").font(.caption).foregroundStyle(.secondary)
                    }
                    Text(preview.space.name).font(.title3.bold())
                    Text(preview.memberCount == 1 ? "1 member" : "\(preview.memberCount) members")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                .padding(.vertical, 4)
                Button("Use a different link", role: .destructive) { invite.clear() }
            } header: {
                Text("Joining")
            } footer: {
                Text("You’ll be in \(preview.space.name) as soon as your account is made.")
            }
        } else {
            Section {
                TextField("Invite link", text: $invite.text)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .onSubmit { Task { await invite.look() } }
                HStack {
                    PasteButton(payloadType: String.self) { strings in
                        guard let text = strings.first else { return }
                        Task { @MainActor in
                            invite.text = text
                            await invite.look()
                        }
                    }
                    Spacer()
                    Button("Look up") { Task { await invite.look() } }
                        .disabled(invite.text.isEmpty || invite.working)
                }
                if let problem = invite.error {
                    Text(problem).foregroundStyle(.red)
                }
            } header: {
                Text(session.inviteOnly ? "Invite link" : "Invite link (if you have one)")
            } footer: {
                Text(session.inviteOnly
                     ? "3den is invite-only for now. Ask someone in a group for an invite link, then open it on this phone or paste it here."
                     : "Paste a group’s link to join it as your account is made.")
            }
        }
    }

    // MARK: Fields

    private var signInFields: some View {
        Section {
            TextField("Username or email", text: $login)
                .textContentType(.username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.emailAddress)
            SecureField("Password", text: $password)
                .textContentType(.password)
                // Passwords are case-sensitive: no capital first letter, no corrections.
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .onSubmit(send)
        }
    }

    /// Each box keeps its name above it, so it's still clear which is which
    /// once it's filled in (a grey hint goes away as soon as you type).
    private var signUpFields: some View {
        Section {
            labeled("Your name") {
                TextField("e.g. Maya Lopez", text: $name)
                    .textContentType(.name)
            }
            labeled("Username") {
                TextField("e.g. maya", text: $username)
                    .textContentType(.username)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            labeled("Email") {
                TextField("you@example.com", text: $email)
                    .textContentType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.emailAddress)
            }
            labeled("Password") {
                SecureField("At least \(AccountRules.minPasswordLength) characters", text: $password)
                    .textContentType(.newPassword)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .onSubmit(send)
            }
        } footer: {
            Text("People will mention you as @username. Use 3–20 lowercase letters, numbers, dots, or underscores.")
        }
    }

    /// A box with its name over it.
    private func labeled(_ label: String, @ViewBuilder _ field: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            field()
                .accessibilityLabel(label)
        }
        .padding(.vertical, 2)
    }

    private var buttonTitle: String {
        if mode == .signUp, let preview = invite.preview { return "Create account and join \(preview.space.name)" }
        return mode.rawValue
    }

    private var canSend: Bool {
        switch mode {
        case .signIn:
            !login.isEmpty && !password.isEmpty
        case .signUp:
            !name.isEmpty && !username.isEmpty && !email.isEmpty && !password.isEmpty
                && Self.inviteReady(inviteOnly: session.inviteOnly, text: invite.text, looked: invite.preview != nil)
        }
    }

    /// Whether sign-up may go ahead, as far as the invite link goes: needed
    /// when invite-only; otherwise optional, but a typed link must have been
    /// looked up (so nobody joins, or fails to join, a group they didn't see).
    static func inviteReady(inviteOnly: Bool, text: String, looked: Bool) -> Bool {
        if looked { return true }
        return !inviteOnly && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// Checked here first, so the obvious mistakes show without a round trip.
    private var localProblem: String? {
        guard mode == .signUp else { return nil }
        return AccountRules.signUpProblem(
            username: username.trimmingCharacters(in: .whitespaces).lowercased(),
            email: email.trimmingCharacters(in: .whitespaces),
            password: password)
    }

    private func send() {
        guard canSend, !isSending else { return }
        if let localProblem {
            error = localProblem
            return
        }
        isSending = true
        error = nil
        let code = invite.preview == nil ? nil : invite.code
        Task {
            defer { isSending = false }
            do {
                switch mode {
                case .signIn:
                    // Signed in with a link in hand: the Groups tab shows it, to join.
                    session.pendingInviteCode = code
                    try await session.signIn(login: login, password: password)
                case .signUp:
                    try await session.signUp(
                        name: name, username: username, email: email, password: password, inviteCode: code)
                }
                password = ""
            } catch {
                session.pendingInviteCode = nil
                self.error = error.localizedDescription
            }
        }
    }
}
