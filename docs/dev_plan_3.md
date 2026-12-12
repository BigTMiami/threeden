# 3den: development plan 3

Status: **in progress** (Dec 10, 2026).
- **On the testing server and TestFlight (0.15.0):** Cycles 11 (tasks), 12
  (the group's page) and 13 (Board and Forum), and Cycle 15 (Files). Files
  has its own plan, [dev_plan_files.md](dev_plan_files.md), and is waiting
  for you to try it.
- **Cycle 14 (Chat):** on the testing server and TestFlight in version
  0.16.0. It's waiting for you to try it (step 14.7).
- **Cycle 16 (group chats on Home):** on the testing server and TestFlight
  in version 0.17.0. It's waiting for you to try it (step 16.5).
- **Cycle 17 (group covers and inviting people):** on the testing server
  and TestFlight in version 0.18.0. It's waiting for you to try it (step
  17.6).
- **Cycle 18 (small group and event pictures):** on the testing server and
  TestFlight (version 0.19.0, Dec 10). Next: try it (step 18.6).
- **Cycle 19 (your profile and picture):** on the testing server and
  TestFlight (version 0.20.0, Dec 10). Next: try it (step 19.6).
- **Cycle 20 (delete my account):** planned (Dec 10). Apple needs it.
  Next: the design note (step 20.1). The server's part (deleting an
  account) was built with the admin site, which uses it.
- **The admin site (0.21.0):** built on your Mac (Dec 11), not deployed.
  See [dev_plan_admin.md](dev_plan_admin.md).
Outlined in step 10.6 of
[dev_plan_notifications.md](dev_plan_notifications.md).

Plan 2 ([dev_plan_2.md](dev_plan_2.md)) made groups, events, the testing
server, notifications and live updates real. Plan 3 adds what a pilot group
would use every day besides events: **tasks**, a **group homepage** that's
saved on the server, **Board, Forum and Chat**, and **Files**. Each cycle
is on the server, the website and the iPhone app.

Background: [architecture.md](architecture.md) §13 for where each area
stands, and the prototype (`prototype/js/modules/`) for how each one
behaves today.

**Who does each step:** 🧑 **You** and 🤖 **Claude**, as in plan 2. Claude
commits only when you ask, and asks before creating, changing or deleting
anything in AWS or your Apple account. Each cycle starts with a design note
that waits for your OK, and ends with "try it" and "review and commit".
File paths are relative to `prod/` unless they say otherwise. Progress:
change ⬜ to ✅. Versions: 0.11.x is Cycle 11, and so on. The exceptions
are Cycle 14, which is 0.16.x, Cycle 16, which is 0.17.x, Cycle 17,
which is 0.18.x, Cycle 18, which is 0.19.x, Cycle 19, which is 0.20.x, and Cycle 20, which is 0.22.x (the admin site, [dev_plan_admin.md](dev_plan_admin.md), took 0.21.x). Cycle 14 was
built after Cycle 15 (0.15.x), and TestFlight won't take a lower version
than one it already has.

---

## Looking back on plan 2 (step 10.6)

Claude's notes, to add to or correct:

- **What worked:**
  - A design note, then your OK, then building. Every cycle's note caught
    something before it was code (the 409 conflict flow in Cycle 7, who
    hears about what in Cycle 10).
  - CI on every push, and `deploy.sh` refusing to deploy anything that isn't
    pushed and green.
  - One browser check per feature. `web_event_editing.py` caught live
    updates overwriting someone's half-typed edit before you ever saw it.
  - TestFlight uploads from the command line, so each hand-over reached
    your phone the same day.
  - The shared permission cases (`shared/permission-cases.json`), run by
    both the server and the website.
- **What was slow or confusing:**
  - Things you found only by using it: no Edit or Delete on the event page,
    the bell not updating in the app, and Copy on the invite link dropping
    the website link. Each was a path no test walked.
  - Apple's setup had surprises: the first push key worked only on the
    Sandbox server, and a tapped push wasn't marked read on a cold start.
  - The seeded demo events have fixed dates, so `e2e/web_events.py` fails on
    the Mac once they've passed (CI is fine, as it seeds fresh).
  - The checks on the Mac slow down a lot when something else heavy is
    running, which shows up as timeouts in the browser checks.
- **What to change:**
  - In each "try it" step, also list the share, copy and open-from-a-link
    paths, and give the iPhone app the same steps as the website.
  - Seed demo dates relative to today (step 11.0).
  - Keep the design-note-first habit. For a big cycle, the note can say
    which steps you'd like to see before the rest is built.

**Still open from plan 2:** Cycle 8's steps 8.22 and 8.30, with Phase H on
hold ([dev_plan_infrastructure.md](dev_plan_infrastructure.md)), and the
items in [open_items.md](open_items.md).

## Questions for you

Each has a default; answer any you'd like to change, or say "use the
defaults".

1. **Your own task list.** In the prototype, your own homepage has "My
   tasks", separate from any group. *Default: yes, one personal list for
   each person, plus each group's lists.*
2. **Saying yes to a task.** In the prototype, someone you assign is
   "waiting" until they tick ✓ on the notification (✕ takes them off).
   *Default: keep it. Assigning someone asks them, and they're on the task
   once they say yes.* The simpler choice is that assigning just assigns.
3. **Grocery lists** (the Lists view of Tasks: items, quantities, store
   sections, "I'll get it"). *Default: next plan, with Kanban.*
4. **Direct messages: encrypted end to end, or not yet?** End-to-end means
   the server can't read them, which changes how they're stored, searched
   and notified, so it's hard to add later. *Default: not yet. Messages are
   encrypted in transit and on disk, and the server can read them (as for
   everything else so far), and end-to-end encryption is its own later
   plan, using Signal's library as `prototype/js/state/e2ee.js` suggests.*
5. **Push for chat.** The prototype only shows unread counts for chat.
   *Default: a push for each direct message and for @mentions; group chat
   messages show as unread counts only, with no push.*
6. **Files: storage and limits.** Files go in S3 (a new bucket for the
   testing server, a few cents a month at pilot size). *Default: up to
   25 MB a file and 1 GB a group, with photos from the iPhone shrunk
   before upload.* Claude will ask before making the bucket.
7. **Who's in the pilot, and when?** Still open from plan 2. It decides
   whether Files or Chat should come sooner.

**Answers (Dec 7):** the defaults for 1–6. 7 is still open. You also asked
to skip waiting at 11.2: Claude builds Cycle 11 through 11.6, and you
review the design note and the build together.

---

## Cycle 11: Tasks

Tasks in the prototype live inside each Tasks module's data on a homepage
(`prototype/js/modules/todo/`). As with events in plan 1, they get their
own tables on the server now, and the website's Tasks module reads and
writes them through the same "copy into the local state" seam as the
calendar (`web/js/api/sync.js`). Cycle 12 then puts them on real homepages.

**Done when:** Maya makes a list in 14 Juniper Lane and assigns Leo "Fix the
porch light", due Friday. Leo gets the notification and a push, says yes on
the phone, and ticks it off. Maya's open web page shows it done, with no
reload.

**In this cycle:**

- **Lists:** several per group (a group's homepage can have several Tasks
  modules), and your own (Question 1).
- **Tasks:** text, done, due date, priority, notes, subtasks, repeat (daily,
  weekly, monthly: ticking it off brings it back with the next due date),
  and several people assigned, with saying yes (Question 2).
- **"I'll take it"** and **Leave**, for yourself.
- **Where they show:**
  - Home's "Your tasks" (web and app);
  - "For you": a group's tasks nobody has taken, due within 14 days or added
    this week, with "Take it";
  - live updates, as for events.
- **Notifications:**
  - "assigned you", with ✓ and ✕;
  - "Remind me" on a task (the morning it's due, or the evening before),
    sent by the worker;
  - both follow your existing email and push settings.
- **Who can do what:** any member adds, edits and ticks off tasks.
  Making, renaming and deleting a group's lists needs `editHomepage`,
  because each list is a module on the group's page. No new permission.

**Next plan:**

- the Board view (Kanban): the server keeps the board fields (`columnId`,
  `color`, the list's `columns`), so boards made on the website aren't lost;
- grocery lists (Question 3);
- "Add to my list" from a group's task;
- tasks in search.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **11.0** Demo seed dates relative to today, so `e2e/web_events.py` passes on the Mac again (plan 2's looking back). *The seed already moves the dates; the Mac just hadn't been reseeded. `make e2e` now runs `make seed` first* | 🤖 Claude | `make e2e` all green on the Mac |
| ✅ | **11.1** Design note (below): tables (`task_lists`, `tasks`, `task_assignees`), endpoints, versions for conflicts (as events have), the notification and live-update keys, and the website and iPhone screens | 🤖 Claude | Note written |
| ⬜ | **11.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ✅ | **11.3** Server: migration, models, endpoints, assignment answers, repeat, and an allowed and a denied test for each. *Migration 0007; `app/tasks/`; `tests/test_tasks.py` (26 tests; 243 in all)* | 🤖 Claude | `make test` passes |
| ✅ | **11.4** Notifications and live updates: "assigned you", answers, reminders from the worker, and live `tasks` messages. *`app/tasks/reminders.py` (the worker checks once a minute); 2 new tests in `tests/test_live.py`* | 🤖 Claude | Tests show who hears about what |
| ✅ | **11.5** Website: the Tasks module and its full page on the server's lists; Home's "Your tasks" and "For you". *`web/js/api/tasks-api.js`; `e2e/web_tasks.py` (11/11); all 119 browser checks pass* | 🤖 Claude | A browser check: make, assign, answer, tick off |
| ✅ | **11.6** iPhone app: a group's lists, your own list, add, tick off, assign, answer an assignment from the notification, and "Your tasks" on Home. *`ios/ThreeDen/Tasks/`; `TasksTests.swift` (9 tests; 103 in all)* | 🤖 Claude | Builds; tests pass |
| ✅ | **11.7** Try it: on the website and the phone (steps written at hand-over) | 🧑 You | Works |
| ✅ | **11.8** Review and commit | 🧑 You | Committed; CI green |

### Design note (step 11.1)

Written Dec 7. You asked to review it together with the build, at 11.6.

#### How tasks are stored

Each list is a row, and each task is a row, the way events are. A list
belongs to a group, or to one person (your own list).

| Table | What's in it |
|---|---|
| `task_lists` | `id`, `space_id` (empty for your own list), `owner_id` (only for your own list), `name`, `board` (the Board view's columns, kept for later), `version`, who made it, when |
| `tasks` | `id`, `list_id`, `text`, `done`, `done_at`, `done_by`, `due` (a date, no time), `priority` (high, medium, low or none), `notes`, `subtasks` (a short list of `{id, text, done}`), `repeat` (daily, weekly, monthly or none), `done_count`, `column_id` and `color` (for the Board view later), `version`, who made and last changed it, `deleted_at` (for Undo) |
| `task_assignees` | `task_id`, `account_id`, `accepted` (yes once they say yes), `assigned_by`, when |
| `task_reminders` | `task_id`, `account_id`, `lead` (`morning` or `evening`), `time_zone`, and the due date it was last sent for |

- **Your own list** is made the first time you open it, named "My tasks".
  Only you can see it, and its tasks can only be assigned to you.
- **A group's lists** are seen by the group's members only. Visitors to a
  public group don't see them yet (public tabs are next plan).
- **Subtasks** are kept inside their task, not as rows of their own: they
  have no people or dates, and they're always saved with the task.
- **Kanban later:** the board fields are saved as they come from the
  website, so a list shown as a board keeps its columns. The order of cards
  within a column isn't kept yet.

#### Who can do what

- Any member of the group can add, change, tick off and delete its tasks,
  and assign them to members of the group.
- Making, renaming or deleting a group's list needs `editHomepage`
  (by default, admins), since each list is a module on the group's page.
- Your own list is yours alone.

#### Assigning someone (Question 2)

- Assigning someone else puts them on the task as **waiting**. They get a
  notification: "Maya asked you to do “Fix the porch light” (14 Juniper
  Lane) · due Fri, Dec 12".
- **✓ (Yes)** keeps them on it, and it's theirs. **✕ (No)** takes them off,
  and tells whoever asked: "Leo passed on “Fix the porch light”" (bell only).
- **"I'll take it"** is the same as Yes for a task you're not on: you're on
  it straight away, with no question. **Leave** is the same as No.
- One endpoint does all four: `PUT /tasks/{id}/me` with `yes` or `no`.

#### Ticking off, and repeats

- Ticking off a task is its own request, with no version, so it never
  clashes with someone editing the text at the same time.
- A **repeating** task, when ticked off, comes straight back undone, with
  its next due date (a day, a week or a month on), its subtasks unticked,
  and `done_count` one higher. Undo puts back the date it had.

#### Changing a task at the same time as someone else

As for events: a change sends the `version` it started from. If someone
else changed the task meanwhile, the answer is **409** with the task as it
is now, and the website and app show the same "changed while you were
editing" choice as for events.

#### Endpoints

| | |
|---|---|
| `GET /spaces/{id}/task-lists` | A group's lists, each with its tasks |
| `POST /spaces/{id}/task-lists` | Make a list (`editHomepage`) |
| `GET /me/task-list` | Your own list (made on first use) |
| `PATCH`, `DELETE /task-lists/{id}` | Rename it, save its board, or delete it with its tasks |
| `POST /task-lists/{id}/tasks` | Add a task (with people, a due date, and the rest) |
| `PATCH /tasks/{id}` | Change a task (with `version`) |
| `PUT /tasks/{id}/done` | Tick it off, or untick it |
| `PUT /tasks/{id}/me` | Yes or No: take it, say yes, say no, or leave |
| `PUT /tasks/{id}/reminder` | Remind me: `morning`, `evening`, or off |
| `DELETE /tasks/{id}`, `POST /tasks/{id}/restore` | Delete, and Undo |
| `GET /me/home` | Gains `my_tasks` (open tasks that are yours, from every group and your own list) and `tasks_to_take` (a group's open tasks nobody is on, due within 14 days or added in the last 7) |

As with events, a new list or task can bring its own `id`, so sending the
same thing twice (a retry) doesn't make two.

#### Notifications

| Kind | Who hears | Emailed and pushed? |
|---|---|---|
| `task_assigned` | Whoever was assigned | Yes |
| `task_declined` | Whoever assigned them, when they say No | No, bell only |
| `task_due` | People who asked to be reminded, at 9 am on the day it's due (`morning`) or 6 pm the evening before (`evening`), in their time zone, if it isn't done yet | Yes |

- Notifications gain a `task_id`, so the bell, email and push can open the
  task. The bell shows ✓ and ✕ on a `task_assigned` line while you're
  still waiting to answer it.
- They follow the email and push settings you already have. There's no
  new setting.
- The worker checks for reminders that are due once a minute. Moving a due
  date means the reminder goes out again for the new date.

#### Live updates

A change to a list or any of its tasks sends `{"t": "tasks", "list": …,
"space": …}` to the people who can see the list (the group's members, or
just you). Open pages reload that list. Assigning someone also rings their
bell, as for events.

#### The website

- A server group's homepage gets one Tasks module for each of its lists,
  the way it gets the Calendar today (`web/js/api/sync.js`). Your own list
  is the Tasks module on your own page.
- Changes in the Tasks module and its full page go to the server
  (`web/js/api/tasks-api.js`, after `events-api.js`): the module's tasks
  before and after each save are compared, and each difference is sent.
- Adding a Tasks module to a server group's page makes a new list on the
  server. Removing one only hides it in this browser until Cycle 12, and
  deleting a list is in the module's menu.
- Home's "Your tasks", "For you" and the bell's ✓ and ✕ keep working as they
  do now, on the server's lists.

#### The iPhone app

- **Home:** a "Your tasks" section (tick off, open), and the group tasks
  nobody has taken, with "Take it".
- **A group:** a Tasks button next to Members, which lists its lists. A list
  shows its open tasks, then done ones. **+** adds a task.
- **Me:** "My tasks", your own list.
- **A task:** text, done, due date, priority, notes, subtasks, repeat, people
  (from the group's members), and Remind me. Swipe to delete, with Undo.
- **Answering:** a "Maya asked you to do this" bar with **Yes** and **No**
  on the task. Tapping the notification (in the bell or a push) opens it.

### How Cycle 11 was built (Dec 7)

What changed from the design note while building it:

- **Who may make a list** is now part of what the server tells apps about a
  group (`allowed.edit_homepage`), so the app only shows **+ New list** to
  people who may use it.
- **The task endpoints' names** all say "task" (`create_task_list`,
  `set_task_reminder`, …), because the iPhone app's code is made from them.
- **Fields older servers don't send** (Home's tasks, a notification's task)
  are optional, so an app talking to an older server still works.
- **Step 11.0** needed no code: the seed already moves the demo's dates to
  today. The Mac just hadn't been reseeded. `make e2e` now reseeds first.

Checked: 243 server tests, 103 iPhone app tests, all 119 browser checks, and
a look at the app's Home in the Simulator (For you showed "Take it", and
Your tasks showed the task Maya asked Leo to do).

### Trying it (step 11.7)

Version 0.11.0, on the testing server and TestFlight (Dec 7). It also runs
on the Mac: open `http://afmstudio.local:8080`, and run the app from Xcode.

**On the website (as Maya):**

1. Open 14 Juniper Lane. Turn on editing and add a **Tasks** module. It
   becomes a list on the server.
2. In the list, type "Fix the porch light". Choose **Leo** under Assign,
   pick a due date, and press **Add**.
3. Open the task's full page. Set **Remind me** to the morning it's due.

**On the phone or in a second browser window (as Leo):**

4. The bell says "Maya asked you to do “Fix the porch light”". Press ✓
   (website) or **Yes, I'll do it** (app).
5. On Home, the task is under **Your tasks**. Tick it off. Maya's open
   page shows it done, with no reload.
6. Under **Me → My tasks** (app) or the Tasks module on your own page
   (website), add a task of your own. Only you see it.

**Also worth trying:**

- **Take it:** a group task nobody is on shows under **For you**.
- **A repeating task:** ticking it off brings it back with its next date,
  and Undo puts the old date back.
- **Editing at the same time:** Maya and Leo both change the same task's
  words. The second to save is asked which to keep.
- **Delete this list for everyone:** at the bottom of a list's full page
  (admins only).

## Cycle 12: A basic group homepage

Today the website builds a server group's homepage in the browser (Up next,
Upcoming events, Calendar), and anything you change there stays in that
browser (`web/js/api/sync.js`, `newGroupCopy`). This cycle saves the page on
the server, so it's the same on every browser and on the phone.

**Done when:** Maya adds a Tasks module and a Document to Juniper's
homepage, and a second tab called "House", on the website. Leo sees the same
page in another browser, and the same modules on his phone.

**In this cycle (basic):**

- **Tabs:** add, rename, reorder and remove. Home stays first, and removing
  a tab moves its modules to Home.
- **Modules:** add, remove, rename, move, and resize (the 12-column grid's
  width and height). The types are:
  - Up next, Upcoming events and Calendar (from the server's events);
  - Tasks (one of the group's lists, from Cycle 11);
  - Document (rich text, cleaned on the server).
  - Board, Forum, Chat and Files join this list in Cycles 13–15.
- **The cover:** none or a preset. Uploading a picture waits for Files.
- **A new group** starts with the same modules as today (or the two picked
  in the website's setup step).
- **Saving:** each change saves at once, with a version for conflicts, and
  a live update for everyone looking at the page.
- **Who can do what:** `editHomepage` for the page, and
  `customizeAppearance` for the cover.
- **iPhone app:** each tab's modules in order, as cards with a summary
  line, as in the prototype's phone layout:
  - Up next: the next event;
  - Tasks: how many are done;
  - Document: its first few lines.
  - Tapping a card opens its event, list or document. Editing the page
    stays on the website.

**Next plan (advanced):**

- page layouts (spotlight, sidebar, channels, and the others) and the
  featured module;
- the phone's own order and widget sizes ("Edit mobile");
- public tabs and what visitors see;
- templates, and "Replace my page";
- suggestions for new groups;
- the "Removed" tab for putting modules back;
- modules shared between groups;
- @mention notifications in Documents;
- the heavy modules (Budget, Sheet, Gantt, Survey, Submissions, Shifts and
  the others).

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **12.1** Design note: tables (`tabs`, `modules` with `jsonb` settings), endpoints, versions, how the website's editor saves, cleaning Document HTML, and the iPhone cards | 🤖 Claude | Note written |
| ⬜ | **12.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ✅ | **12.3** Server: migration (existing groups get today's three modules), models, endpoints, permission tests | 🤖 Claude | `make test` passes |
| ✅ | **12.4** Website: the editor and tab bar save to the server; the "stays in this browser" note goes; live updates refresh an open page | 🤖 Claude | A browser check: two people, one page |
| ✅ | **12.5** iPhone app: a group's tabs and module cards, opening each | 🤖 Claude | Builds; tests pass |
| ⬜ | **12.6** Try it | 🧑 You | Works |
| ✅ | **12.7** Review and commit | 🧑 You | Committed; CI green |

### Design note (step 12.1)

Written Dec 7. You asked to skip waiting at 12.2: Claude builds through
12.5, and you review the note and the build together at 12.6.

#### How a page is stored

| Table | What's in it |
|---|---|
| `pages` | one row for each group: `space_id`, `tabs` (a list of `{id, name}`, Home first), `cover` (`none`, or a preset's name), `version`, who changed it last, and when |
| `page_modules` | one row for each module: `space_id`, `id` (made by the app, like `mod-x1y2`), `tab`, `position`, `type`, `title`, `span` (width, 3–12 columns), `rows` (height, 5–40), `settings` (for Tasks: which list), and for a Document its `doc_title`, `doc_html` and `doc_version`; `deleted_at` (so Undo can bring it back, words and all) |

- **The types this cycle:** Up next, Upcoming events, Calendar, Tasks and
  Document. Others are refused until their cycle.
- **The Calendar stays.** It holds the group's events on the website, so
  the server keeps one on every page, and the website hides its remove
  button on these groups.
- **A page is made the first time it's asked for.** It gets today's
  three modules (Up next, Upcoming events, Calendar), plus a Tasks module
  for each list the group already has. So the groups already on the
  testing server need no special step.
- **A new group** starts the same way. Any modules picked in the website's
  setup step are then added like any other change.

#### Saving

- **The layout** (tabs, the modules and their order, sizes and names, and
  the cover) is sent as one whole, with the version it started from:
  `PUT /spaces/{id}/page`. If someone else saved first, the answer is
  409 with their page. The website then shows their page and says
  "Someone else changed this page at the same time; make your change
  again."
- **A Document's words** are saved on their own, so typing doesn't fight
  with layout changes: `PUT /spaces/{id}/page/modules/{module}/document`,
  with the Document's own version. A clash asks which to keep, as events
  and tasks do.
- **Cleaning Document HTML:** the server keeps only the tags and
  attributes the website's own cleaner keeps (`web/js/utils/sanitize.js`):
  headings, bold and the like, lists, checklists, links (http, https and
  mailto only), tables, and @mention chips. Pictures and videos wait for
  Files (Cycle 15). It uses Python's own HTML reader, so nothing new is
  installed. Up to 200 KB of text.
- **Lists made on the phone** ("+ New list") are added to the end of the
  Home tab by the server. The website makes the module first and then
  the list, so it asks the server not to add another one.
- **Deleting a list for everyone** also takes its module off the page.
- **Live updates:** any change sends `{"t": "page", "space": …}` to the
  group's members. An open page on the website or phone reloads it. On
  the website, a module someone else added shows a note, "Maya added
  “Chores” to this page", so it isn't missed below the fold (your
  feedback in `docs/Feedback.md`).

#### Who can do what

- Any member can see the page.
- Changing tabs and modules, and a Document's words, needs `editHomepage`
  (admins, by default). The cover needs `customizeAppearance`.
- Anything else in the website's editor on these groups (page layouts,
  "Edit mobile", public tabs, other module types) isn't offered yet.

#### The iPhone app

The group's screen becomes its page. If there's more than one tab, a
switch at the top picks one. Then each module is a card, in order:

| Card | Shows | Tapping it opens |
|---|---|---|
| Up next | the next event, and when | the event |
| Upcoming events | the next three events | all the group's events (today's list) |
| Calendar | how many events this month | all the group's events |
| Tasks | the list's name, "2 of 5 done" | the list |
| Document | its title and first few lines | the Document, to read |

+ (new event), Tasks and Members stay in the toolbar. Editing the page,
and writing in Documents, stay on the website for now.

### How Cycle 12 was built (Dec 7)

What changed from the design note while building it:

- **No migration step for existing groups.** A page is made the first time
  anyone opens it, with today's three modules and a Tasks module for each
  list the group already has. So the groups on the testing server get
  their page the first time someone opens them, with nothing to run by hand.
- **Renaming a Tasks module renames its list**, since the list's name is
  what the phone shows.
- **Lists a browser had hidden are gone.** Before, taking a Tasks module off
  a page hid its list in that browser only. Now the page decides: a list
  without a module isn't on the page, for anyone. It's still on the phone's
  Tasks screen.
- **Modules the server doesn't keep yet** (a Board or Chat someone added in
  their own browser before this cycle) are dropped from these groups'
  pages. They only ever lived in that one browser.
- **What the website hides on these groups for now:** page layouts, "Edit
  mobile", public tabs, and the Calendar's remove button. The module list
  offers only Up next, Upcoming events, Tasks and Document.
- **A cover photo** you upload stays in your browser only; preset covers
  are saved. The app doesn't show covers yet.

Checked: 257 server tests (14 new), 108 iPhone app tests (5 new), and 129
browser checks (10 new, in `web_pages.py`: Maya adds a Document, writes in
it, adds a Tasks module and a House tab, and Leo's open page shows each
one, with "Maya added …"). The older browser checks waited for the "stays
in this browser" note, so they now wait for the group's Calendar. While
the Mac was very busy, `web_events.py` timed out at a different step each
run; it passed all 15 on a rerun. The app's new screens
weren't looked at in the Simulator: that's the first thing to try below.

### Trying it (step 12.6)

Version 0.12.0, on the testing server and TestFlight (Dec 7). It also
runs on the Mac: open `http://afmstudio.local:8080`, and run the app from
Xcode.

**On the website (as Maya, an admin of 14 Juniper Lane):**

1. Open 14 Juniper Lane. The note under the group's name saying changes
   "stay in this browser" is gone.
2. Click **Edit**, then **Edit this page**. The module list on the side
   offers Up next, Upcoming events, Tasks and Document.
3. Click **Document**. Write a few lines in it.
4. Click **Tasks**. Add a task to the new list.
5. Click **+ Add tab** and name it "House". With House showing, click a
   module in the list to add it there.
6. Click **Done editing**.

**In a second browser window (as Leo):**

7. Open 14 Juniper Lane. The page is the same as Maya's, with the House
   tab.
8. With Leo's page open, have Maya add another Document. Leo's page shows
   it with no reload, with a note: "Maya added “Document” to this page".

**On the phone (as Leo):**

9. Open **Groups**, then 14 Juniper Lane. The screen is now the page: Up
   next, Upcoming events, Calendar, the Tasks list and the Document, as
   cards. A switch at the top picks Home or House.
10. Tap each card: Up next opens the event; Upcoming events and Calendar
    open the events by day; Tasks opens the list; the Document opens to
    read.

**Also worth trying:**

- **Editing at the same time:** Maya and Leo both write in the same
  Document. The second to save is asked which to keep.
- **Remove a module, then Undo:** a removed Document comes back with its
  words.
- **A plain member** (Leo in Eastside Mutual Aid) sees the page but has no
  Edit button for it.

## Cycle 13: Board and Forum

**Done when:** Maya posts "Rent is due Friday" on Juniper's Board and pins
it for a week. Leo gets a notification, comments from the phone, and Maya's
open page shows his comment. Leo starts a Forum thread, and Maya, who
follows it, hears about each reply.

**Board, in this cycle:**

- Posts, with an optional title.
- Comments and likes.
- Pins that end (a day, three days, a week, two weeks, or until unpinned).
- Edit and delete.
- Seen and unread, and the All, Unread, Pinned and Mine filters.
- Search within the Board.
- Notifications: a new post reaches the group (as `news`, which muting
  the group silences). A comment reaches the post's author, then earlier
  commenters ("also replied"). @mentions in posts and comments reach the
  person mentioned.
- Who can do what: `postAnnouncements`, `pinPosts`, and `moderate` for
  removing other people's posts.

**Board, next plan:** polls, RSVPs and sign-ups on posts, photos and files
(after Cycle 15), and posts in members' feeds.

**Forum, in this cycle:**

- Threads with tags, and replies (nested, up to four levels).
- Pin and lock.
- Edit and delete (a deleted reply stays as "[deleted]" if others replied).
- Follow a thread, and "3 new" counts.
- Who can start threads and who can reply (everyone or admins).
- Notifications: a reply reaches the thread's followers. @mentions reach
  the person mentioned. New threads reach the group only if the forum says
  so.

**Forum, next plan:** votes and "hot" sorting, Q&A with a best answer,
anonymous posts, the approval queue, reports, and polls and photos.

**iPhone app:** the Board and Forum cards on a group's page, open a post or
thread, post, comment and reply, and like.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **13.1** Design note: tables (`posts`, `post_comments`, `threads`, `thread_replies`, follows, and seen state), endpoints, notifications, live updates, and cleaning rich text | 🤖 Claude | Note written |
| ⬜ | **13.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ✅ | **13.3** Server: Board, with its notifications and permission tests | 🤖 Claude | `make test` passes |
| ✅ | **13.4** Server: Forum, likewise | 🤖 Claude | `make test` passes |
| ✅ | **13.5** Website: the Board and Forum modules and full pages on the server | 🤖 Claude | A browser check for each |
| ✅ | **13.6** iPhone app: Board and Forum | 🤖 Claude | Builds; tests pass |
| ⬜ | **13.7** Try it | 🧑 You | Works |
| ✅ | **13.8** Review and commit | 🧑 You | Committed; CI green |

### Design note (step 13.1)

Written Dec 7. You asked to skip waiting at 13.2: Claude builds through
13.6, and you review the note and the build together at 13.7.

#### How posts and threads are stored

Each Board and each Forum is a module on a group's page (Cycle 12), so
their posts belong to that module. A group can have more than one of each.

| Table | What's in it |
|---|---|
| `board_posts` | `id`, the group and module, `author_id`, `title` (optional), `body`, the pin (`pinned_at`, `pinned_by`, `pin_until`: empty means until unpinned), `created_at`, `edited_at`, `deleted_at` |
| `board_comments` | `id`, `post_id`, `author_id`, `body`, `created_at`, `edited_at` |
| `board_likes` | who liked which post |
| `board_seen` | who has seen which post (an author has always seen their own) |
| `forum_threads` | `id`, the group and module, `author_id`, `title`, `body`, `tag`, `pinned`, `locked`, `created_at`, `edited_at`, `last_reply_at`, `deleted_at` |
| `forum_replies` | `id`, `thread_id`, `parent_id` (the reply it answers, if any), `author_id`, `body`, `created_at`, `edited_at`, `deleted` |
| `forum_follows` | who follows which thread (the author and everyone who replies follow on their own) |
| `forum_seen` | when each person last opened each thread, for "3 new" |

- **A Forum's settings** (its tags, who can start threads, who can reply,
  whether new threads notify everyone, and its guidelines) go in a new
  `settings` field on the module's row.
- **Text is plain text,** as it is on the website today: no HTML, so
  nothing needs cleaning. Up to 10,000 characters a post or reply.
  @mentions are written as "@maya".
- **A deleted reply** that others answered stays as "[deleted]"; one with
  no answers disappears.
- **Not saved yet** (next plan): polls, RSVPs, sign-ups, photos and files
  on posts; votes, best answers, anonymous posts, reports and the approval
  queue in the Forum. The website hides those buttons on these groups.

#### Who can do what

| | Who |
|---|---|
| See posts and threads, like, comment | any member |
| Post on the Board | `postAnnouncements` (members, by default) |
| Pin a post, pin a thread | `pinPosts` (admins) |
| Edit a post, comment or reply | its author |
| Delete one | its author, or `moderate` (admins) |
| Start a thread, reply | as the Forum's settings say (everyone, or admins) |
| Lock a thread, change the Forum's settings | `moderate` |

#### Notifications

| What happens | Who hears | How |
|---|---|---|
| A new Board post | the group, except anyone who muted it | bell (and a push for those who chose all pushes) |
| A comment on your post | you | bell, email and push |
| Another comment on a post you commented on | you ("also replied") | bell |
| A reply in a thread you follow | you | bell |
| A new thread | the group, only if the Forum is set to say so | bell |
| An @mention of you | you | bell, email and push |

Someone mentioned hears it once, as a mention. Tapping a notification
opens the Board or the thread.

#### Saving and live updates

- Each action is its own request: post, edit, delete, pin, like, seen,
  comment, and the same for threads and replies. Apps make the ids, so
  sending something twice doesn't make two.
- Two people editing the same post at once: the last one saved wins.
  (Posts are short and usually written by one person, so there's no
  "which to keep" question here, unlike events and tasks.)
- Live updates: `{"t": "board", "space": …, "module": …}` and
  `{"t": "forum", …}`. An open Board or Forum loads again.

#### The iPhone app

- **Cards** on the group's page: the Board shows its newest post (or the
  pinned one) and how many are unread; the Forum shows its newest thread
  and how many have new replies.
- **Board:** the posts, newest first with pins on top. Tap one to read
  it with its comments, like it, and comment. **+** writes a post.
- **Forum:** the threads. Tap one to read it with its replies (nested),
  reply to it or to a reply, and follow or unfollow. **+** starts a
  thread.

### How Cycle 13 was built (Dec 7)

What changed from the design note while building it:

- **An older website tab could delete a new Board or Forum.** The
  website's page code from Cycle 12 only sent back the module kinds it
  knew. A tab still open on that code, saving the page, left out a Board it
  didn't know, which removed it. Now the website sends back every module
  the server gave it, even kinds it doesn't know yet. Tabs opened before
  this fix still have the old code until they're reloaded.
- **Redraws no longer close an open thread.** On the website, the Forum
  page now remembers which thread is open (and any form you have open)
  when the page redraws for a live update. And when the server's answer
  to your own action shows nothing new, there's no redraw at all.
- **The Forum's "votes", reports, best answers, anonymous posts and
  approval queue** are hidden on these groups, along with the Board's
  photos, files, polls, RSVPs, sign-ups and "Show in members' Feeds". They
  come next plan.
- **Tapping a Board or Forum notification** opens the post or thread, on
  the website and in the app (from the bell, or a push).

Checked: 273 server tests (16 new), 114 iPhone app tests (6 new), and all
147 browser checks, with two new ones: `web_board.py` (Maya posts and pins
for a week; Leo is told, comments and likes; Maya's open Board shows his
comment) and `web_forum.py` (Leo starts a thread; Maya follows it; Leo
replies; Maya is told and her open thread shows the reply). The app's new
screens weren't looked at in the Simulator.

### Trying it (step 13.7)

Version 0.13.0. It's on the Mac only for now. Open
`http://afmstudio.local:8080`, and run the app from Xcode. If you have a
tab open from before, reload it first.

**On the website (as Maya):**

1. Open 14 Juniper Lane. Click **Edit**, then **Edit this page**, and add
   a **Board** and a **Forum**. Click **Done editing**.
2. On the Board's card, click **+ Post**. Write "Rent is due Friday",
   choose **Pin for 1 week**, and click **Post**.

**On the phone (as Leo):**

3. The bell says Maya posted. Tap it: the post opens.
4. Like it, and write a comment. Maya's open Board shows the comment
   with no reload.
5. Back on the group's page, the Board and Forum have cards. Open the
   Forum and start a thread with **+**.

**On the website (as Maya):**

6. Open the Forum, open Leo's thread, and click **Follow**.
7. When Leo replies from the phone, Maya's bell says so, and her open
   thread shows the reply.

**Also worth trying:**

- **Reply to a reply** on the phone (**Reply** under it): it shows
  indented, on the phone and the website.
- **@mentions:** write "@leo" in a post or comment. Leo hears about it
  even if he muted the group.
- **Forum settings** (website, admins): only admins start threads, or
  tell everyone about new threads.
- **Delete a reply someone answered:** it stays as "[deleted]".

## Cycle 14: Chat and messages

**Started Dec 8,** after Cycle 15 (Files) was built.

One kind of conversation serves both a group's Chat module and direct
messages. A group chat's people are the group's members, and a direct or
small-group conversation has its own list of people. New messages reach
open screens over the live connection from Cycle 10.

**Done when:** Leo messages Maya from his phone. She gets a push, and her
open Messages page on the website shows it at once. In Juniper's Chat, Maya
reacts to Leo's message, and his unread count goes back to zero once he
reads it.

**In this cycle:**

- **Group chat:** # general (more channels in the next plan).
- **Direct messages,** and small conversations you start with a few people
  (rename, leave).
- **Messages:** text, edit, delete (leaving "Message deleted"), the four
  quick reactions, and reply-as-a-quote.
- **Unread counts:** per conversation, on the Messages page, the Chat
  card, and the app's tab bar.
- **Blocking someone** hides your direct conversation with them. Blocking
  was wanted before the pilot (architecture.md §13).
- **Notifications** (Question 5): a push for direct messages and
  @mentions, and a new kind, `messages`, in the settings.
- **End-to-end encryption:** as Question 4 decides.

**Next plan:**

- channels, side threads, pinned messages, and disappearing messages;
- photos and files (after Cycle 15), voice notes, video, and event cards;
- typing indicators;
- searching messages.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **14.1** Design note: tables (`conversations`, `conversation_members`, `messages`, `message_reactions`), loading older messages a page at a time, unread state, live messages, push, and blocking | 🤖 Claude | Note written |
| ⬜ | **14.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ✅ | **14.3** Server: conversations, messages, reactions, read state, blocking, and tests | 🤖 Claude | `make test` passes |
| ✅ | **14.4** Push for direct messages and @mentions, and live messages | 🤖 Claude | Tests show who hears about what |
| ✅ | **14.5** Website: the Messages page and the Chat module on the server | 🤖 Claude | A browser check: two people talking |
| ✅ | **14.6** iPhone app: a Messages tab, conversations, sending, reactions, and unread counts | 🤖 Claude | Builds; tests pass |
| ⬜ | **14.7** Try it: on the website and the phone, with pushes | 🧑 You | Works |
| ⬜ | **14.8** Review and commit | 🧑 You | Committed; CI green |

### Design note (step 14.1)

Written Dec 8. You asked to skip waiting at 14.2: Claude builds through
14.6, and you review the note and the build together at 14.7.

#### Three kinds of conversation

| Kind | Who's in it | Example |
|---|---|---|
| `direct` | two people | Leo and Maya |
| `small` | a few people someone picked (up to 20), with an optional name | "Saturday ride" |
| `group` | everyone in a group, always: it's the group's Chat module | 14 Juniper Lane's # general |

- **Who you can message:** people you share a group with. (Friends come
  later, with the rest of the social features.)
- **A direct conversation is found, not made twice:** starting one with
  Maya again opens the one you already have.
- **A group's chat** is made the first time someone opens its Chat
  module. It's listed in Messages while the module is on the group's
  page. Only # general for now; adding channels comes next plan.

#### How it's stored

| Table | What's in it |
|---|---|
| `conversations` | `id`, `kind`, `name`, the group and module (group chats only), `created_by`, `created_at`, `last_message_at` |
| `conversation_members` | who's in a direct or small conversation (`joined_at`, `left_at`), and, for everyone, `read_at`: how far they've read |
| `messages` | `id`, `conversation_id`, `author_id`, `body` (plain text, up to 4,000 characters), `reply_to_id` (the message it quotes), `created_at`, `edited_at`, `deleted_at` |
| `message_reactions` | who reacted to which message with which of the four (👍 ❤️ 😂 🎉) |
| `blocks` | who blocked whom |

- **A deleted message** stays in its place as "Message deleted", with its
  words and reactions gone. A reply that quoted it says the same.
- **In a group's chat,** people's rows in `conversation_members` hold only
  how far they've read. Who's in it comes from the group's members.

#### Loading a page at a time

Opening a conversation loads its newest 50 messages. "Show earlier
messages" at the top loads the 50 before those, and so on. (Ask for the
messages before message X.)

#### Unread

- **Unread messages** are ones from other people, not deleted, sent after
  your `read_at`. Before you've read anything, that's from when you joined
  the conversation (or the group).
- **Opening a conversation** marks it read up to the newest message on
  screen. Sending a message marks it read too.
- **Counts show** on each conversation in Messages, on the Chat card,
  and as one total: on the website's Messages tab, and in the app's tab bar.
- **The app's icon badge** becomes the bell's unread count plus unread
  messages.

#### Who can do what

| | Who |
|---|---|
| Read and send | anyone in the conversation (for a group's chat, any member) |
| Edit a message | its author |
| Delete a message | its author; in a group's chat, also `moderate` (admins) |
| React, reply with a quote | anyone in it |
| Rename, leave | anyone in a `small` conversation (a direct one can't be renamed or left, and a group's chat is left by leaving the group) |

#### Blocking

- **Block someone** from your direct conversation with them (or from your
  account's "Blocked" list on the website). They aren't told.
- **Your direct conversation with them is hidden from you.** It comes
  back if you unblock them.
- **Neither of you can send** in that direct conversation, or start a new
  one. If they open it, they see "You can't message this person."
- **No pushes** from someone either of you blocked, including @mentions in
  a group's chat.
- **Group chats and small conversations** still show their messages. The
  Board, Forum and the rest don't change with blocking yet; that's in
  [open_items.md](open_items.md).

#### Pushes (Question 5)

| What happens | Who hears | How |
|---|---|---|
| A message in a direct or small conversation | everyone else in it | a push: "Maya: are you coming?" |
| An @mention in a group's chat | the person mentioned | a push: "Maya in 14 Juniper Lane's chat: @leo …" |
| Any other message in a group's chat | nobody | unread counts only |

- **Message pushes don't go in the bell,** which is for everything else.
  Each person's unread counts in Messages already show them.
- **A new setting, Messages** (on or off): pushes for messages and chat
  @mentions. It's on by default, and doesn't depend on the other two settings.
- **No emails for messages.**
- **Muting a group doesn't stop an @mention** in its chat, as on the Board.
- **Tapping a message push** opens that conversation.
- **What a push says passes through Apple** (as every push does), so it
  includes the first 120 characters of the message.

#### Live updates

`{"t": "chat", "conversation": …}` goes to everyone in the conversation
whenever a message is sent, edited, deleted or reacted to, or the
conversation is renamed or someone leaves. Marking it read sends the same
message only to you, so your other screens' counts go down. An open
conversation loads its newest messages again; the list of conversations
loads again for its counts and order.

#### Endpoints

    GET    /conversations                          yours, newest first, with unread counts and the total
    POST   /conversations                          start one: one person (direct) or several (small)
    GET    /conversations/{id}                     its newest 50 messages
    GET    /conversations/{id}/messages?before=…   the 50 before a message
    PATCH  /conversations/{id}                     rename (small)
    POST   /conversations/{id}/leave               leave (small)
    PUT    /conversations/{id}/read                read up to a message
    POST   /conversations/{id}/messages            send (the app makes the id)
    PATCH  /messages/{id}                          edit
    DELETE /messages/{id}                          delete
    PUT    /messages/{id}/reactions                react, or take it back
    GET    /spaces/{id}/chats/{module}             a group's chat (made the first time)
    GET    /me/blocks, PUT /me/blocks/{account}    who you blocked; block or unblock

#### End-to-end encryption (Question 4)

Not yet. Messages are encrypted on the way and on disk, and the server
can read them, as for everything else. On the server's conversations, the
website hides the prototype's lock and safety numbers.

#### Not in this cycle

These are hidden on the server's conversations: photos, files, voice
notes, events and blogs in messages; side threads; pins; disappearing
messages; and new channels. They come next plan.

#### The website

- **Messages** lists the server's conversations, and **New message**
  starts one with people from your groups.
- **A group's Chat module** shows its chat.
- **Actions:** send, edit, delete, react, reply with a quote, rename,
  leave, and block. Delete has no Undo here, as with Files.

#### The iPhone app

- **A Messages tab,** with the unread total on it: your conversations,
  newest first, each with its unread count.
- **Open a conversation:**
  - the messages, with "Show earlier messages" at the top;
  - a box to write in;
  - a long press on a message reacts, replies, edits or deletes it.
- **New message** (the pencil at the top) starts a conversation with
  people from your groups.
- **The ⋯ menu** renames or leaves a small conversation, or blocks the
  other person in a direct one.
- **A group's Chat card** shows its newest message and unread count, and
  opens the chat.
- **Settings:** the new Messages switch, in notification settings.

### How Cycle 14 was built (Dec 8)

What changed from the design note while building it:

- **The version is 0.16.0, not 0.14.0.** TestFlight already has 0.15.0,
  and it won't take a lower version.
- **On the phone, a group's Chat is made when its page loads,** not when
  someone first opens the chat. The Chat card needs the conversation to
  show its newest message and unread count.
- **On the phone, choosing a reaction you already gave takes it back.**
  The menu shows it as "Take back 👍".
- **On the website, Block is in a direct conversation's header,** next to
  the person's name. Unblock is in Account → Privacy → Blocked and muted,
  as before.

Checked:
- **Server:** 299 tests pass, 14 of them new.
- **iPhone app:** 127 tests pass, 7 of them new.
- **Browser checks:** all 177 pass, including the new `web_chat.py`. In it, Maya writes in Juniper's Chat card, and Leo's open
  Messages shows it as unread. Leo opens it and reacts with 👍. Then Leo
  sends Maya a direct message, and her open Messages shows it. She replies,
  quoting it, and Leo's open conversation shows the reply with the quote.

Not checked: the app's new screens weren't looked at in the Simulator, and
no real push was sent, since pushes only reach a real phone.

Also fixed: `web_files.py` (Cycle 15) uploaded through "the first file box
on the page". When Juniper's page had another Files module, that box was
the other module's, so the check's files went there. It now clicks **Upload
files** in its own module, as a person would.

### Trying it (step 14.7)

Version 0.16.0, on the Mac for now. Open `http://afmstudio.local:8080`, and
run the app from Xcode on your phone (pushes don't reach the Simulator). If
you have a tab open from before, reload it first.

**On the website (as Maya):**

1. Open 14 Juniper Lane. Click **Edit**, then **Edit this page**, and add
   a **Chat**. Click **Done editing**.
2. In the Chat card, write "Who's around Saturday?" and press Enter.

**On the phone (as Leo):**

3. The **Messages** tab shows 1 unread. Open it: 14 Juniper Lane's chat is
   at the top. Open it, and the count goes back to zero.
4. Long-press Maya's message and choose 👍. Maya's open card shows it.
5. On the group's page, the Chat card shows the newest message.
6. In Messages, tap **New message** (the pencil at the top right), choose
   Maya, tap **Start**, and send "Are you coming to the meeting?".

**On the website (as Maya):**

7. Open **Messages**: Leo's message is there, unread, with no reload.
   (There's no push on the website.)
8. Hover over his message, click ↩ (Reply), and answer. On Leo's phone,
   the reply shows with his message quoted above it.

**Pushes (with the app in the background or the phone locked):**

9. Maya sends Leo another direct message: his phone gets a push saying
   "Maya: …". Tapping it opens that conversation.
10. Maya writes "@leo can you get the door?" in Juniper's chat: Leo gets a
    push. A message without "@leo" brings no push, only the unread count.

**Also worth trying:**

- **Edit and Delete** your own message (on the website, hover over it; on
  the phone, long-press it). A deleted message stays as "Message deleted".
- **A small conversation:** start one with two people, rename it, and
  leave it from the ⋯ menu (phone) or the header (website).
- **Block:** from a direct conversation's ⋯ menu (phone) or its header
  (website). The conversation disappears for you, and the other person sees
  "You can't message this person." Unblock on the website in Account →
  Privacy → Blocked and muted, or on the phone from the ⋯ menu.
- **Turn message pushes off** in the app's notification settings (the new
  Messages switch), or on the website in Account → Notifications.
- **Show earlier messages** appears at the top once a conversation has
  more than 50 messages.

## Cycle 15: Files

**Moved to its own plan (Dec 8):** [dev_plan_files.md](dev_plan_files.md).
It has the steps, the design note, how files get to and from S3, what
SeaweedFS is for, and how to make the bucket. Step numbers stay 15.x.

## Cycle 16: Group chats on Home

**Started Dec 9,** after Cycle 14. You asked for it after trying the
group chats: each group's chat lives on its own page, so with several
groups you have to visit each one to see what's new.

Home gets one place that shows the newest messages from **all your
groups' chats** together, each labeled with its group. You can reply right
there, and the reply goes to that group's chat. It isn't a new chat room
that spans groups: that would put people from different groups in one
conversation, and 3den only lets you message people you share a group with.

**Done when:** Leo has Home open on the website. Maya writes in Juniper's
chat, and Leo's Home shows her message, marked unread, with no reload. He
replies from Home: the reply shows in Juniper's chat, quoting her message,
and the chat is no longer unread for him. On his phone, Home shows the same
message, and he can hide Juniper's chat from Home.

**In this cycle:**

- **Group chats on Home:** the newest messages from all your groups' chats,
  newest first, with the group's name on each. Unread ones stand out.
- **Reply from Home.** The reply box says where it goes ("Reply in 14
  Juniper Lane"), and the reply quotes the message.
- **Show or hide each group's chat on Home.** It's a choice for each person.
  A busy group can't push the quiet ones out of sight.
- **Open the full chat** from a message's group name.

**Not in this cycle:** direct and small conversations on Home (the Messages
tab has those); board and forum posts on Home (a "what's new in your groups"
feed, maybe in the next plan).

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **16.1** Design note | 🤖 Claude | Note written |
| ✅ | **16.2** Server: the newest messages across your group chats, a page at a time, and showing or hiding a group's chat on Home | 🤖 Claude | `make test` passes |
| ✅ | **16.3** Website: Group chats on the Dashboard, with replies and the show-or-hide choice | 🤖 Claude | A browser check: Leo sees Maya's message on Home and replies |
| ✅ | **16.4** iPhone app: Group chats on the Home tab | 🤖 Claude | Builds; tests pass |
| ⬜ | **16.5** Try it: on the website and the phone | 🧑 You | Works |
| ⬜ | **16.6** Review and commit | 🧑 You | Committed; CI green |

### Design note (step 16.1)

Written Dec 9. You asked Claude to go straight on to building it, so you
review the note and the build together at 16.5.

**What counts as read.** Seeing a message on Home doesn't mark it read: you
might just scroll past it. It's read once you open the group's chat or
reply from Home. (Replying marks everything up to your reply as read, as
sending in the chat always has.)

**Server:**

- `GET /me/group-messages?before=<message id>`: the newest 20 messages
  from your groups' chats, newest first, and whether there are earlier ones.
  Each message comes with its group (id and name), its Chat module, and
  whether it's unread for you. Deleted messages are left out, and so are
  chats you hid from Home and chats whose module was taken off the page.
- `PUT /conversations/{id}/home` with `{"shown": false}` hides a group's
  chat from your Home; `true` shows it again. It's saved in a new column,
  `conversation_members.on_home`, which defaults to shown. Only a group's
  chat can be hidden, since only group chats are on Home.
- The conversation list gains `on_home` for each group chat, so apps can
  show the choice.
- **Live updates:** nothing new. A new message in a group's chat already
  sends `{"t":"chat"}` to the group's members, and Home reloads its list
  when one comes. Hiding a chat sends `{"t":"chat"}` to you alone, so your
  other open screens catch up.

**Website:** a new part of the Dashboard on your homepage, **Group chats**,
after For you. The card shows the newest 4; the full Dashboard page shows 20
at a time, with **Show earlier**, and a **Choose groups** list with a
checkbox for each group's chat. Each message has a **Reply** button that
opens a box under it. The part only shows when you're signed in to the
server.

**iPhone app:** a **Group chats** section on the Home tab, after For you,
with the newest 5. Tapping a message opens its chat in the Messages tab;
**Reply** opens a sheet that says where the reply goes. **See all** opens
the full list, with **Show earlier** and **Choose groups**.

### How Cycle 16 was built (Dec 9)

What changed from the design note while building it:

- **The "For groups" and "For messages" starting homepages** pick only
  some Dashboard parts. Group chats was added to both. The usual starting
  homepage shows every part, so it has Group chats too. A homepage whose
  Dashboard was customized before keeps its own choice: add Group chats
  under the full Dashboard's **Customize**.
- **On the phone, the link under the section says "Choose groups"** when
  all the messages already fit on Home, and "See all" when there are more.
- **The section stays hidden on the phone** until one of your groups has a
  Chat. On the website, the Dashboard part says so instead.

Checked:
- **Server:** 302 tests pass, 3 of them new.
- **iPhone app:** 130 tests pass, 3 of them new. Home was also looked at in
  the Simulator: the section shows Maya's message, unread, with Reply.
- **Browser checks:** all 191 pass, including the new
  `web_home_chat.py`. In it, Maya writes in Juniper's chat, and Leo's open
  Dashboard shows the message, unread, with no reload. Leo replies from
  Home, and the server has the reply in Juniper's chat, quoting Maya's
  message. Then he hides Juniper's chat from Home and shows it again.

### Trying it (step 16.5)

Version 0.17.0, on the Mac for now. Open `http://afmstudio.local:8080`,
and run the app from Xcode on your phone. Reload any website tab left open
from before.

**Getting ready (on the website, as Maya):** open 14 Juniper Lane, click
**Edit**, then **Edit this page**, and add a **Chat**. Click **Done
editing**. For two groups' chats, do the same on another group Leo is in.

**On the website (as Leo):**

1. Open your homepage. The Dashboard has a new part, **Group chats**.
2. In another window, as Maya, write "Who's around Saturday?" in Juniper's
   Chat card. Leo's Dashboard shows it, with a blue dot (unread), and with
   no reload.
3. Click **Reply** next to it. The box says "Reply in 14 Juniper Lane".
   Write "Me!" and press Enter. In Juniper's chat, Leo's reply shows Maya's
   message quoted above it, and the dot is gone.
4. Click **Open the full dashboard**, then **Choose groups**. Untick 14
   Juniper Lane: its messages leave Group chats. Tick it again.

**On the phone (as Leo):**

5. The Home tab has a **Group chats** section, after For you. (On a small
   phone, scroll down.)
6. Tap a message: its chat opens in the Messages tab.
7. Back on Home, tap **Reply**. The sheet says "Reply in 14 Juniper Lane".
   Send it, and check that it shows in the chat.
8. Tap **Choose groups** (or **See all**, then **Choose groups**) and
   turn a group off.

## Cycle 17: Group covers and inviting people

**Started Dec 9.** You asked for three things after making a new group:

1. Making a group didn't ask for a picture. A group's cover (the wide
   picture at the top of its page) could only be added later, in Group
   settings on the website.
2. The iPhone app didn't show covers, and couldn't change them.
3. There was no way to add someone who already has a 3den account. The
   only way in was the invite link.

**Done when:** Leo makes a group on the website with a cover photo, and the
cover shows on the group's page and on its tile in Groups. On his phone,
the group's screen shows the cover across the top, and the Groups list
shows it next to the name. He changes the cover from the phone. Then he
invites Maya by her username. Maya gets a notification, sees the invitation
on her Groups page, and accepts. She's in the group.

**In this cycle:**

- **A cover photo when you make a group,** on the website and the phone.
  It's optional.
- **Covers on the phone:** across the top of a group's screen, and as a
  small picture on each group in the Groups list. People who are allowed
  to change the cover can do it from the phone: a photo, one of the
  ready-made designs, or none.
- **Invite people who are already on 3den,** by username, or picked from
  a list of people in your other groups. They get a notification and
  accept or decline it. Members see who's been invited, and can cancel an
  invitation.

**Not in this cycle:** inviting by email address (it would tell anyone
whether an email has an account); adding someone straight into a group
without asking them first; a cover on the website's "Create a group" form
that's one of the ready-made designs (the photo is enough to start; the
designs stay in Group settings).

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **17.1** Design note | 🤖 Claude | Note written |
| ✅ | **17.2** Server: groups come with their cover; saving just the cover; invitations | 🤖 Claude | `make test` passes |
| ✅ | **17.3** Website: a cover photo on "Create a group"; Invite people in Members; Invitations on the Groups page | 🤖 Claude | A browser check: Leo invites Maya, and she accepts |
| ✅ | **17.4** iPhone app: covers, a cover photo on New group, Invite people, and Invitations | 🤖 Claude | Builds; tests pass |
| ✅ | **17.5** Deploy to the testing server and TestFlight | 🤖 Claude | 0.18.0 on both |
| ⬜ | **17.6** Try it: on the website and the phone | 🧑 You | Works |
| ⬜ | **17.7** Review and commit | 🧑 You | Reviewed |

### Design note (step 17.1)

Written Dec 9. You asked Claude to build and deploy it straight away, so
you review the note and the build together at 17.6.

**Invite, not add.** Someone you invite has to say yes before they're in
the group. That's how the prototype works for invite-only groups, and every
new group is invite-only. It means nobody ends up in a group, or gets its
notifications, without choosing to. **Who can invite:** the same people who
can share the invite link. In an invite-only group that's every member;
otherwise, the people who manage members.

**Server:**

- **Groups come with their cover.** Each group in `GET /me/spaces` (and
  the other places a group is sent) now has `cover`: none, a ready-made
  design, or a photo. So the Groups lists can show covers without loading
  each group's page.
- **`PUT /spaces/{id}/cover`** saves just the cover. It needs the "Change
  how the group looks" permission, like the cover in Group settings. It
  saves the cover without sending the whole page, which is what the phone
  and the new-group form need. A group's `allowed` gains
  `customize_appearance`, so the apps know whether to offer it.
- **Invitations**, in a new table, `space_invitations` (the group, the
  person, who invited them, and when):
  - `POST /spaces/{id}/invitations` with a `username` or an `account_id`.
    It says so if there's no one with that username, if they're in the
    group already, or if they're invited already. Someone who blocked you,
    or whom you blocked, looks the same as no one with that username.
  - `GET /spaces/{id}/invitations`: who's been invited and is still
    deciding.
  - `DELETE /spaces/{id}/invitations/{account id}`: cancel one. The
    person who sent it, or anyone who manages members, can.
  - `GET /spaces/{id}/people-to-invite`: people in your other groups who
    aren't in this one or invited to it. This is the "pick from a list"
    choice.
  - `GET /me/invitations`: your invitations, each with the group, its
    description and member count, and who invited you.
  - `POST /me/invitations/{group id}/accept` puts you in the group;
    `DELETE /me/invitations/{group id}` says no. Whoever invited you
    isn't told you said no.
  - Joining another way (the invite link) clears your invitation.
- **A new notification,** "Leo invited you to 14 Juniper Lane". It counts
  as "needs you", so it's emailed and pushed, as your settings allow. It
  opens the invitation.
- **Live updates:** an invitation sends `{"t":"space"}` to the group's
  members and to the person invited, so open Members screens and Groups
  pages update.

**Website:**

- **"Create a group"** gets an optional **Cover photo**. After the group
  is made, the photo is uploaded and set as its cover.
- **Group settings → Members** gets **Invite people:** a box for a
  username, with suggestions from your other groups as you type, and the
  list of people invited who haven't answered yet, each with **Cancel**.
- **The Groups page** gets **Invitations**, above your groups, with
  **Accept** and **Decline**.
- **The Groups page's tiles** show each server group's cover straight
  away (before, a tile showed it only after the group's page had been
  opened on that computer).

**iPhone app:**

- **New group** gets **Add a cover photo**.
- **A group's screen** shows the cover across the top. If you're allowed
  to change it, **Change cover** offers: choose a photo, one of the
  ready-made designs, or no cover.
- **The Groups list** shows each group's cover as its small picture, in
  place of its initials.
- **Members** gets **Invite people:** type a username, or pick someone
  from your other groups; and who's been invited, with Cancel.
- **The Groups tab** shows **Invitations** at the top, with Accept and
  Decline. Tapping the notification opens the Groups tab.

### How Cycle 17 was built (Dec 9)

What changed from the design note while building it:

- **The Groups page's tiles already showed covers** on the website, since
  the website loads each group's page when it syncs. Nothing needed to
  change there.
- **If the cover photo fails while making a group** (on the website or the
  phone), the group is still made and opened. The website says the photo
  wasn't saved; on the phone, the group's screen offers **Add a cover**, so
  it can be tried again there.
- **On the phone, Change cover sits on the cover itself,** at its bottom
  right. A group with no cover shows **Add a cover** at the top instead,
  for those who can change it.
- **The phone draws the ready-made designs as simple gradients.** The
  website's Brick, Blueprint, Night sky and Stripes have patterns (bricks,
  grid lines, stars, stripes); on the phone they're plain colors close to
  the website's.
- **A fix to last cycle's browser check:** Leo had added a Chat to
  Juniper's page on the Mac, so during the check Juniper had two chats with
  the same name in **Choose groups**, and the check unticked the wrong one.
  It now picks the chat by its id. (Two chats in one group look the same in
  Choose groups; that's rare, so it's left as it is.)
- **For looking at screens in the Simulator,** the app (only when run from
  Xcode) can be told which group to open when it starts.

Checked:
- **Server:** 309 tests pass, 7 of them new.
- **iPhone app:** 138 tests pass, 8 of them new. The Groups tab, an
  invitation, and a group's screen with its cover were also looked at in
  the Simulator.
- **Browser checks:** all 206 pass, including the new
  `web_invite_people.py`. In it, Leo makes a group with a cover photo, and
  the group's page and its tile show it. Maya has her Groups page open;
  Leo invites her by username, and her page shows the invitation with no
  reload. She accepts, and she's in the group.

### Trying it (step 17.6)

Version 0.18.0, on the testing server (testing.threeden.com) and in
TestFlight. Reload any website tab left open from before.

**On the website:**

1. As Leo, click **Create a group**. Give it a name, and under **Cover
   photo** choose a photo. Create it: the photo is across the top of its
   page, and on its tile on the Groups page.
2. Open its **Settings**, then **Members**. Under **Invite people**, type
   `@maya` (suggestions from your other groups show as you type) and click
   **Invite**. Maya shows under it, "waiting for an answer".
3. As Maya, in another browser: the bell has "Leo invited you to …", and
   the **Groups** page has it under **Invitations**. Click **Accept**: the
   group opens, and you're in it.

**On the phone:**

4. On the **Groups** tab, each group with a cover shows it as its small
   picture.
5. Open a group you run. The cover is across the top. Tap **Change cover**
   (or **Add a cover**), and pick a photo or one of the designs.
6. Tap **+**, then **New group**. Tap **Add a cover photo**, pick one, and
   create the group: it opens with the cover.
7. In a group, tap **Members**. Under **Invite people**, tap someone from
   your other groups, or type a username and tap **Invite**.
8. As the person invited (on the website, or another phone): the
   invitation is at the top of the Groups tab, with **Accept** and
   **Decline**. Tapping the notification opens it too.

---

## Cycle 18: Small group and event pictures

**Planned Dec 10.** After trying Cycle 17, you asked for two things:

1. **A small picture for each group, made from its cover.** It goes next
   to tasks, chats and events wherever more than one group can show up,
   such as Home. Today those places show the group's name in small
   gray text, or its initials.
2. **Event covers that stick.** "Create an event" asks for a cover photo,
   but on the testing site the photo is never saved to the server. It
   shows in that browser until the page reloads, then it's gone. The
   phone never sees it. Events should keep their cover, show it, and get
   a small picture too. When an event has its own picture, it shows with
   the group's small picture.

**Done when:** Chaz is in PBallers and Endless Tigers, and both groups
have a cover. He makes an event in each one, one with a cover photo and
one without. Home on the website and on his phone shows a small picture
next to each event, task and group chat. You can tell which group each
item is from without reading its name. The event with a cover shows its
own small picture, with the group's on its corner. The event page on the
website, and the event's screen on the phone, show the cover across the
top. It's still there after a reload, and on the other device.

**In this cycle:**

- **A small picture for each group**, from its cover:
  - **A photo cover:** a small square cut from the photo.
  - **One of the ready-made designs:** a small square of that design.
  - **No cover:** the group's initials on a colored square, as Home's
    Groups list shows today.
- **Event covers saved on the server**, so they last and show on every
  device. The phone shows them, and can add or change one.
- **A small picture for each event that has a cover.** It's cut from the
  cover, with the group's small picture on its corner.
- **Where the small pictures go**, on the website and the phone:
  - Home: **Needs you**, **Coming up**, **Your tasks** and **Group
    chats**.
  - The **Messages** list, next to each group chat.
  - The bell's list of notifications.

  Inside one group (its page, its calendar), items don't get the group's
  small picture, since they're all from the same group.

**Not in this cycle:**

- **A group picture separate from its cover.** The small picture is always
  made from the cover. Choosing a different one could come later.
- **An emoji for an event.** The website's form has one, but like the
  cover, it's never saved to the server. It stays that way for now.
- **Small pictures in other places,** such as Explore, search, and
  people's own pictures.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **18.1** Design note | 🤖 Claude | Your OK |
| ✅ | **18.2** Server: small cover pictures; event covers | 🤖 Claude | `make test` passes |
| ✅ | **18.3** Website: small pictures on Home, Messages and the bell; event covers saved | 🤖 Claude | A browser check: an event's cover is still there after a reload, and Home shows the small pictures |
| ✅ | **18.4** iPhone app: small pictures; event covers shown, added and changed | 🤖 Claude | Builds; tests pass |
| ✅ | **18.5** Deploy to the testing server and TestFlight | 🤖 Claude | 0.19.0 on both |
| ⬜ | **18.6** Try it, with PBallers and Endless Tigers | 🧑 You | Works |
| ⬜ | **18.7** Review and commit | 🧑 You | Reviewed |

### Design note (step 18.1)

Written Dec 10. You OK'd it the same day: the corner circle, with the
group's name kept alongside the picture.

**What it looks like.** The small picture is a rounded square, about the
height of two lines of text, at the start of the row.

- **A task or a group chat** shows the group's small picture.
- **An event with a cover** shows the event's small picture. The group's
  small picture sits on its bottom-right corner as a small circle with a
  white ring, like the "online" dot on a profile picture.
- **An event with no cover** shows just the group's small picture.
- **Your own items** ("My calendar", "My list") show your initials.

The group's name stays in the line under the item's title, for screen
readers and for anyone who doesn't know the pictures yet.

```
 ┌────┐
 │ 🏀 │  Pickup game            Sat 10am · PBallers
 └──◉─┘     ← the event's photo, with the PBallers circle on its corner
 ┌────┐
 │ 🐯 │  Bring the cones        Due Fri · Endless Tigers
 └────┘     ← a task: just the group's small picture
```

**Why save a separate small picture.** A cover photo is up to 1600 pixels
wide. Home might show 20 rows, and loading 20 full-size photos to show 20
thumbnails would be slow on a phone. So when someone picks a cover photo,
the website or phone also cuts a 128 × 128 pixel square from it and
uploads that too. The square comes from the part of the photo that shows
in the banner. The website and the phone already shrink photos before
uploading, so the server needs no new image software.

**Covers picked before this cycle** don't have a small picture yet. They
show the full photo shrunk down. That works, but it's slower. Picking the
cover again makes the small one.

**Server:**

- **A group's `cover`** gains `small_file_id`, the small square. `PUT
  /spaces/{id}/cover` takes it with the photo.
- **Events get a `cover`:** none, or a photo. It includes the photo's
  framing (which part shows, and how far it's zoomed in, as the
  website's cover editor already saves) and its small square. It's in
  every event the server sends, and saving it works like any other change
  to the event. If two people change the cover at once, the second gets
  the usual "this changed" message.
- **`POST /events/{id}/cover/uploads`** gives an upload link for an event
  cover or its small square. Whoever can edit the event can use it. The
  file counts toward the group's storage, like every file.
- **Who can see an event's cover:** anyone who can see the event. That
  includes people invited who aren't in the group. Today only a group's
  members can open its files.
- **Clean-up:** the nightly clean-up already removes cover photos that
  were uploaded but never used. It now also counts event covers and small
  squares as in use.

**Website:**

- **The event cover is saved.** "Create an event" and **Customize page**
  upload the photo and its small square, then save the cover on the event.
  The Feed, the event card and the event page already show covers. Now
  they show the server's cover, and it lasts.
- **Group covers:** choosing a cover photo in Group settings, or on
  **Create a group**, also uploads the small square.
- **The small pictures** go on Home, the Messages list and the bell, as
  described above.

**iPhone app:**

- **An event's screen** shows its cover across the top. The event form
  gets **Add a cover photo** and **Remove**. It only lets you pick the
  photo, not frame it; it uses the middle of the photo. Framing stays on
  the website.
- **Change cover** on a group's screen, and **New group**, also upload the
  small square.
- **The small pictures** go on Home (Coming up, Needs you, Your tasks,
  Group chats), the Messages tab and the notifications list.
- **Pictures are saved on the phone** after they first load, so scrolling
  Home doesn't load them again.

**Your answers (Dec 10):**

1. **Both pictures:** the corner circle, as drawn above.
2. **The gray group name** stays, alongside the small picture.

### How Cycle 18 was built (Dec 10)

What changed from the design note while building it:

- **The upload link for an event's cover belongs to the group,** not the
  event: `POST /spaces/{id}/event-covers/uploads`. On the website, an
  event and its cover photo are made together, so the photo has to go up
  before the event exists. Anyone who can add events to the group can use
  it. A photo that isn't used within a day is deleted, as with group
  covers.
- **A server event's cover can be changed on the website.** Before, the
  event page hid **Customize page** for events saved on the server. Now
  they get **Change cover**, which changes only the cover. The page's
  other sections aren't saved on the server yet.
- **Moving or zooming an event's photo later** (on the website) doesn't
  remake its small square. The square stays cut from where the photo was
  when it was first added.
- **Where the small picture sits:**
  - **Home's Coming up:** just after each event's date square.
  - **Group chats on Home (website):** the group's picture starts the row,
    and the writer's small face is next to their name.
  - **The bell (website and phone):** the group's picture is a small
    circle on the corner of the people's faces, not a square of its own.
  - **Messages:** only group chats get one. One-to-one and small chats
    keep their people's faces.
- **Groups with no cover** show their initials on one of seven colors.
  A group always gets the same color, on the website and the phone.
- **If a cover photo doesn't upload,** the event is still saved, and a
  message says the photo wasn't. If only the small square fails, the
  cover is saved without it.
- **On the phone,** only events get a cover photo, not calendar entries.
  The photo is used as it is: moving and zooming it stays on the website.
  Pictures are kept in memory once loaded, so each one loads only once
  while the app is open.
- **Release order:** the 0.19 iPhone app expects each event to come with
  its cover, so it can't load events from a 0.18 server. The testing
  server goes to 0.19.0 before TestFlight testers get the new app.

Checked:
- **Server:** 315 tests pass, 6 of them new. They cover a group's small
  square, an event keeping its cover, who can upload one, someone invited
  from outside the group seeing it, and the clean-up keeping covers in
  use.
- **iPhone app:** 148 tests pass, 10 of them new. Home's small pictures
  were also looked at in the Simulator.
- **Browser checks:** all 222 pass, including the new `web_small_pictures.py`.
  In it, Leo makes a group with a cover photo and adds an event with
  **Change cover**. The server keeps both covers and their small squares,
  and the event's cover is still there after a reload. Home shows the
  event's small picture with the group's circle on its corner, and
  initials for a group with no cover.

### Trying it (step 18.6)

Version 0.19.0, on the testing server (testing.threeden.com) and in
TestFlight. Use an account that's in both **PBallers** and **Endless
Tigers**. If it's only in one, invite it to the other with **Invite
people** (Cycle 17).

**On the website:**

1. Open each group's **Settings**, then **Cover**, and choose a photo.
   Use two photos that look different. (A cover chosen before 0.19.0
   still works, but choosing it again makes its small square, so Home
   loads faster.)
2. In **PBallers**, make an event with a cover photo. In **Endless
   Tigers**, make one with no cover. Add a task in each group, and send a
   message in each group's chat.
3. Reload the event in PBallers. The cover is still there. Tap **Change
   cover** on the event's page to move or zoom the photo, or pick
   another one.
4. Go to **Home**. Each event, task and group chat has a small picture.
   The PBallers event shows its own photo, with the PBallers circle on its
   corner. The Endless Tigers items show the Endless Tigers picture.
5. Open **Messages** and the bell. Each group's items show that group's
   small picture.

**On the phone:**

6. **Home** shows the same small pictures.
7. Open the PBallers event. Its cover is across the top.
8. Edit the Endless Tigers event, tap **Add a cover photo**, and save.
   Home shows its new small picture, and the website does too after it
   updates.

---

## Cycle 19: Your profile and picture

**Planned Dec 10.** You tried to add a picture to Leo's profile on the
testing site and got "@leo is taken." Two things were wrong:

1. **The "taken" check was wrong.** The website still keeps the practice
   demo's pretend people, and one of them is also called "leo". The check
   found him and stopped.
2. **Real accounts can't change their profile.** The server had no way
   to take a new name, photo or bio. Save profile only changed that one
   browser, and the next sign-in undid it.

**Done when:** Leo adds a photo to his profile on the website and changes
his bio. Chaz sees Leo's photo next to Leo's messages, in PBallers'
member list and on Leo's RSVP. On his phone, Chaz sees the same photo.
Leo changes his photo on his phone, and the website shows the new one.

**In this cycle:**

- **Your profile is saved on the server:** your name, username, a line
  about you (bio), the color behind your initials, and your photo.
  - A username someone else has gets "@name is taken" from the server.
    The pretend demo people no longer count.
  - Your photo is a 256 × 256 square, cut from the middle of the picture
    you pick.
- **Everyone signed in sees your photo** wherever your name shows up
  with a face: chats, members, RSVPs, the bell, task assignees.
- **The website:** Account settings > Profile saves to the server.
- **The iPhone app:** the Me tab shows your photo, with **Edit profile**
  to change your photo, name, username, bio and color. Faces show photos
  in Chat, Messages, members and notifications.
- **Your own things on Home** ("My calendar", "My list") show your photo
  instead of your initials (Cycle 18's small pictures).

**Not in this cycle:**

- **Changing your email.** That needs a check that the new address is
  yours. The website shows your email, but it can't be changed yet.
- **"I can help with."** It stays in the practice demo only. The website
  hides it for real accounts.
- **Old @mentions.** If you change your username, messages that already
  say "@leo" keep saying it.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **19.1** Plan | 🤖 Claude | Your OK (Dec 10: "fully develop it and deploy it") |
| ✅ | **19.2** Server: profile changes and photos | 🤖 Claude | `make test` passes |
| ✅ | **19.3** Website: Profile saves to the server; photos everywhere | 🤖 Claude | A browser check: Leo's photo and bio are still there after a reload, and someone in his group sees the photo |
| ✅ | **19.4** iPhone app: Edit profile; photos on faces | 🤖 Claude | Builds; tests pass |
| ✅ | **19.5** Deploy to the testing server and TestFlight | 🤖 Claude | 0.20.0 on both |
| ⬜ | **19.6** Try it | 🧑 You | Works |
| ⬜ | **19.7** Review and commit | 🧑 You | Reviewed |

### Design note (step 19.1)

**On the server:**

- **New fields on each account:** `bio` (up to 300 characters), `color`
  (one of the website's avatar colors, or none) and `photo_id`.
- **Profile photos get their own table,** `account_photos`. They aren't
  part of any group, so they don't count toward a group's space. As with
  group files, the picture goes straight from the browser or phone to
  storage, and is deleted from storage when its row goes.
- **New routes:**

  | Route | What it does |
  |---|---|
  | `PATCH /me` | Change your name, username, bio, color or photo |
  | `POST /me/photo/uploads` | An upload link for a new photo (at most 2 MB) |
  | `POST /me/photo/{id}/done` | The upload has finished |
  | `GET /photos/{id}/link` | A link to a photo, for the phone |
  | `GET /photos/{id}/open` | Opens a photo, for the website |

- **Who sees a photo:** anyone signed in, like your name and username.
- **Everywhere a person is listed** (members, RSVPs, chats, tasks,
  notifications), they now come with `photo_id` and `color`.
- **Tidying:** a photo that was uploaded but never used, or that was
  replaced, is deleted.

### How Cycle 19 was built (Dec 10)

- **Why "@leo is taken":** the website checked usernames against every
  person it knew, and the practice demo has a pretend Leo. For real
  accounts, the website now only checks the username's letters. The
  server decides whether it's taken.
- **Server:** the routes are as planned in the design note. Photos are
  saved under `photos/` in the same storage folder as group files, so
  the testing server needed no AWS changes. A new photo replaces the old
  one as soon as you save, and the old one is deleted. Migration 0015
  adds the fields and the table.
- **Website:** Save profile uploads a new photo first, then saves. Your
  email shows but can't be changed. "I can help with" is hidden. Old
  photos saved only in a browser are replaced by what the server has.
- **iPhone app:**
  - The Me tab shows your face, name, username and bio, with **Edit
    profile**. A picked photo is cut to its middle square.
  - Faces with photos show in notifications, members (and invites and
    join requests), the Messages list, conversations, Home's group chats
    and an event's guests.
  - Task assignees show only names on the phone, so they have no face to
    change.
- **Checked:** 321 server tests (6 new), 160 iPhone tests (12 new), and
  all 234 browser checks, including a new check,
  `e2e/web_profile.py`.

### Trying it (step 19.6)

On testing.threeden.com and TestFlight 0.20.0, with Leo and someone in
PBallers with him.

**On the website, as Leo:**

1. Open **Account settings**. Leo's own username no longer says "@leo is
   taken." when he presses **Save profile**.
2. Press the pencil on his picture, **Upload a photo**, and write a line
   in **About you**. Press **Save profile**. Reload: both are still there.
3. Change his username to someone else's. Saving says that username is
   taken, and his own stays as it was.
4. Go to **Home**. His own items ("My calendar", "My list") show his
   photo.

**As the other person:**

5. On the website, open PBallers' members, its Chat, and an event Leo
   answered. Leo's face is his photo.
6. On the phone, the same places show his photo, and so do the bell's
   notifications from him.

**On Leo's phone:**

7. Open the **Me** tab. It shows his photo and bio. Tap **Edit profile**,
   pick a different photo, and save. The website shows the new one after
   a reload.

---

## Cycle 20: Delete my account

**Planned Dec 10.** Apple says that if people can make an account in an
app, they must also be able to delete it in that app. A link to email us
isn't enough. 3den can't delete an account yet, so Apple's review could
turn down a build, either for TestFlight's outside testers or for the App
Store.

**Done when:** Chaz deletes his account on his phone. He can't sign in
any more, and his username is free for someone else. PBallers still works
for Leo: Chaz is gone from its members, and his old messages say they're
from a deleted account. The same works on the website.

**In this cycle:**

- **A "Delete my account" button,** on the website (Account settings) and
  in the iPhone app (Me tab). It's easy to find, as Apple asks.
  - You type your password to confirm, so someone holding your unlocked
    phone can't do it.
  - It says plainly what will go and what will stay.
- **What goes:** your profile, photo, sign-ins on every device, your phone's
  push sign-up, your notifications, your own calendar and list, and your
  place in every group.
- **Groups you own:** you hand each one to someone else first, or delete
  it. A group with only you in it is deleted with your account.
- **What stays, so groups still make sense:** your messages, posts and
  files in groups. They show "Deleted account" instead of your name and
  face.

**Decided (Dec 11):**

1. **Right away.** There's no waiting period. Once you confirm, the
   account is gone.
2. **Your messages and posts stay,** marked "Deleted account", so a
   group's conversations don't have holes in them.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **20.1** Design note | 🤖 Claude | Your OK |
| ⬜ | **20.2** Server: delete an account | 🤖 Claude | `make test` passes |
| ⬜ | **20.3** Website: Delete my account | 🤖 Claude | A browser check: Chaz deletes his account, can't sign in, and Leo sees "Deleted account" in PBallers' Chat |
| ⬜ | **20.4** iPhone app: Delete my account | 🤖 Claude | Builds; tests pass |
| ⬜ | **20.5** Deploy to the testing server and TestFlight | 🤖 Claude | 0.22.0 on both |
| ⬜ | **20.6** Try it | 🧑 You | Works |
| ⬜ | **20.7** Review and commit | 🧑 You | Reviewed |

---

## After this plan

Candidates for dev_plan_4.md, besides each cycle's "next plan" list:

- **Kanban and grocery lists** (Cycle 11).
- **The advanced homepage** (Cycle 12).
- **Web Push and the calendar feed** (`/cal/<token>.ics`).
- **Passkeys,** and emailed sign-in links for forgotten passwords.
- **Search and Explore,** and the rest of **Safety:** reports, a moderation
  queue, and child accounts.
- **Android,** once the API settles.
- **An admin site:** servers, costs, people, usage and features. Built
  on your Mac (Dec 11): [dev_plan_admin.md](dev_plan_admin.md).
