# Offline tasks on the phone (owner, 2026-11-08)

> "I want app worked without tail scale too basics add tasks see tasks and etc when it connects to tailscale after
> syncs to computer"

The phone app reaches Roost only through the gateway on the Mac (over Tailscale). Without it, today the whole app
is covered by the offline screen. This plan keeps the basics working with no connection: **see your tasks, add a
task, tick one done**, and sends what you did to the Mac the next time it answers.

Decisions made overnight by Claude Code (the owner may change them; each is small to undo):

- **O1. Only tasks work offline.** Chat, bots, money and notes still need the Mac; their screens keep the offline
  screen. The offline screen gains **Open my tasks**, which opens the offline tasks screen.
- **O2. What the phone keeps:** the last open-task list it saw (the same `sort=due` list the Tasks tab shows) and a
  queue of changes made offline. Both live in `flutter_secure_storage` (already a dependency; encrypted on the
  phone), never in a plain file. Signing out clears both.
- **O3. Adding offline:** you type a line as usual. It is queued as the raw line with the moment you typed it and a
  new client id. The list shows it at once, in a "Waiting to sync" group with the raw line as its title.
- **O4. Syncing an added line:** `POST /api/tasks/offline` `{client_id, text, typed_at}`. The server reads the line
  with `now = typed_at` (so "tomorrow" means the day after you typed it), never hands it to a bot (handing needs your
  confirm), and when a part would need a question (an unknown `#project`, a slice it can't use, a repeat it can't
  say) that part stays as plain words in the title. It never guesses. A line with no title words is created from
  the whole line as typed.
- **O5. No duplicates:** `tasks.client_id` (schema v43, a plain id, unique per user). Sending the same client id
  again returns the task it already made (200, `created: false`), so a sync cut off half-way is safe to repeat.
- **O6. Done offline:** a tick is queued as `complete <task id>` and the row shows as done. On sync it is
  `POST /api/tasks/{id}/complete`; a 404 (already done or deleted on the Mac) counts as synced. A tick on a task
  added offline waits for that task's add first.
- **O7. When it syncs:** the moment the app reaches the gateway again (the reachability hooks), on pull to
  refresh, and once at app start when signed in. Changes go one at a time, oldest first. A network miss, a 401,
  403 or 429, or any 5xx (`tailscale serve` answers 502 while the gateway is down or restarting) stops the round
  and keeps the queue. Any other 4xx (but the 404 above) drops that one change and lists it once as "Couldn't sync:
  <line>", so one bad line never blocks the rest.
- **O8. After a sync** the list is loaded again from the server, which replaces the kept copy.

## Server (Python)

- Schema v43: `ALTER TABLE tasks ADD COLUMN client_id TEXT` and a unique index on `(user_id, client_id)` where it is
  not null. Additive, as every migration.
- `POST /api/tasks/offline`: body `OfflineTaskIn {client_id: uuid str, text: 1..QUICK_LINE_MAX, typed_at: ISO
  datetime, not more than OFFLINE_TYPED_AT_MAX_AGE_DAYS old and not in the future past OFFLINE_CLOCK_SKEW_S}`
  (pydantic, `extra="forbid"`). Reply: the task (`task_out`) plus `created`.
- `TaskStore.find_by_client_id(user_id, client_id)`; `TaskService.create(..., client_id=None)`.
- Tests: the read uses `typed_at`; no bot is assigned; an unknown project stays in the title; the same client id
  twice makes one task; another user's client id makes a new task for you (ids are per user); bad bodies are 422.

## Phone (Flutter)

- `lib/board/tasks/offline/`: `offline_store.dart` (the kept list and the queue, JSON in secure storage, immutable
  lists), `offline_queue.dart` (models: `QueuedAdd`, `QueuedDone`), `offline_sync.dart` (`OfflineSync.run`, one
  change at a time per O7), `offline_tasks_screen.dart` (the list, the add line, the tick, the "Waiting to sync"
  group and the "Couldn't sync" line).
- The Tasks tab saves each list it loads to the store (O2), and the offline screen's **Open my tasks** opens the
  offline screen, which needs no connection.
- `TaskItem.toJson` for the kept copy.
- Tests with `FakeAdapter`: a queued add syncs with its typed time and client id; a network miss keeps the queue; a
  4xx drops one change and keeps the rest; a done on an offline add waits for it; a 404 on complete counts as synced;
  sign out clears the store.

## Offline 2 (owner, 2026-11-15)

> "in offline can I edit tasks, add tasks and etc, all that things, check expenses, dates, times and anything?"

O1 is widened: with no connection the phone now edits tasks fully, shows them by day with their times, and keeps
money. Chat, bots, notes and documents still need the Mac; the offline screen says so in one line. O2–O8 stay as
they were; these rules add to them.

- **O9. The offline screen's entries:** Tasks (`/offline-tasks`), Calendar (`/offline-calendar`) and Money
  (`/offline-money`), under "These still work on this phone and sync when Roost is back:", then "Chat, bots, notes
  and documents need your Mac."
- **O10. What a kept task can do offline:** tick and untick (an untick takes back a tick still waiting; nothing is
  sent), edit the title, notes and priority (Save changes), the due (applies at once, the same Due sheet as online:
  quick picks, a date, a time, No date clears it), add / tick / rename / delete steps (at once), and Delete (after a
  confirm).
- **O11. One queue, in order, played over the kept copy.** Every change is queued oldest first in the same secure
  store (`offline_changes.dart`: `QueuedEdit`, `QueuedDelete`, `QueuedStepAdd`, `QueuedStepEdit`,
  `QueuedStepDelete`, `QueuedExpense`, beside O3's add and O6's tick). The kept copy is never changed in place: the
  screens draw it with the queue played over it (`offline_view.dart`), so a change shows at once, and after a sync
  the server's list replaces it (O8). A kept list's day groups are reckoned again from each due day, so a list kept
  days ago still puts yesterday's task under Overdue.
- **O12. Only what changed, last write wins per field.** An edit holds only the fields that differ from the task as
  it was opened; a second edit of the same task (or step) folds into the waiting one, the newer value of a field
  winning. Edits sync as the online calls do: `PATCH /api/tasks/{id}` (`title`, `description`, `priority`,
  `due_date` as the server reads it: `2026-11-16` or `2026-11-16T09:30` on the account's clock, `null` clears),
  `POST /api/tasks/{id}/steps`, `PATCH /api/tasks/{id}/steps/{step_id}` (`title`, `done`),
  `DELETE /api/tasks/{id}/steps/{step_id}` and `DELETE /api/tasks/{id}`.
- **O13. Never a client-side id on the wire.** A change to a task added offline waits behind its add, and once the
  add syncs it points at the real task id; a step added offline has a client id (`offline-<uuid>`) until its add
  syncs (the new step is read from the task the server answers with), then its later changes point at the real step
  id. Deleting something added offline just takes it, and every change on it, out of the queue; deleting a kept task
  drops its waiting changes and queues the delete. If an add is refused, the changes waiting on it go with it.
- **O14. A 404 is "gone on the Mac" and counts as synced.** A tick, a delete or a step delete on a gone task or step
  is silently fine. An edit, a step add or a step edit is listed once as "Couldn't sync: <title>", and the other
  changes on that task (or that step) leave with it, so one gone task gives one line. A 404 on an offline add or
  expense is a refusal (O7). O7's stop and drop rules are unchanged.
- **O15. Calendar:** the kept tasks (with every waiting change) grouped Overdue, Today · <date>, Tomorrow · <date>,
  each later day, then No date; within a day an untimed task ("All day") comes first, then by time. Times are on
  the account's clock and the header names it ("Times are Madrid time."). Tasks added offline sit under "Waiting to
  sync" ("Its date is read when it syncs") until their own date is known. A tap opens the task as on Tasks.
- **O16. Money kept:** whenever the Money tab opens (all money, not a project's) and after an expense is added
  there, the phone keeps `GET /api/money/range` for the last `offlineMoneyDays` (60) days, with the moment it was
  kept. The offline Money screen shows those rows and the server's own sums as they were ("As of Sun 15 Nov,
  10:00"; "N expenses · €… since <day>"); the phone never adds money up.
- **O17. Adding an expense offline:** the same quick line as online ("€12 lunch yesterday") is queued as typed with
  its typed time and a new client id, shown at once under "Waiting to sync", and synced by
  `POST /api/money/offline` `{client_id, text, typed_at}`. After a round that sent an expense, the kept money loads
  again.

### Server

- Schema v50: `ALTER TABLE money_expenses ADD COLUMN client_id TEXT` and a unique index
  `idx_money_expenses_client_id` on `(user_id, client_id)` where it is not null. Additive.
- `POST /api/money/offline` (`roost/gateway/routes/money_offline.py`): the body is `OfflineLineIn`
  (`roost/gateway/routes/offline_line.py`, shared with `POST /api/tasks/offline`: a uuid `client_id`, `text`
  1..`QUICK_LINE_MAX_LENGTH` with words, an aware `typed_at` within `OFFLINE_TYPED_AT_MAX_AGE_DAYS` and
  `OFFLINE_CLOCK_SKEW_S`, `extra="forbid"`). It reads the line with `read_expense_line` exactly as
  `POST /api/money/parse` would, `now = typed_at`; a part that would need a question (`project_question`,
  `day_problem` such as a day after the typed moment, `repeat_problem`, `income_problem`) is read again with that kind
  skipped, so its words stay in the note: it never guesses, and an unknown project files under General. A line with
  no amount, an amount it can't read, or a note or vendor too long is a 422. It adds what the phone's line would
  have added (`expenseBodyOf`: amount, the shown currency, project, note, vendor, star, money in, a repeat) and
  answers the expense row plus `created`. The same client id again answers 200 with the expense it already made,
  even one deleted since (`ExpenseStore.find_by_client_id`, `ExpenseClientIdTaken` on a race).
- Tests: `tests/test_money_offline.py`, `tests/test_migrations_v50.py`.

### Phone

- `lib/board/tasks/offline/`: `offline_changes.dart` (the change kinds), `offline_queue.dart` (`OfflineTasks`: the
  kept list and money, the queue and its folding rules), `offline_view.dart` (the queue played over the kept copy),
  `offline_sync.dart` (each kind's call, O14, `keepRecentMoney`), `offline_task_page.dart` and
  `offline_task_steps.dart` (the task editor), `offline_agenda.dart` and `offline_agenda_screen.dart` (Calendar);
  `lib/board/money/offline_money_screen.dart` (Money).
- Tests: `test/board/offline/offline_queue_test.dart` (folding and the view), `offline_sync_edits_test.dart` (every
  sync rule above with `FakeAdapter`), `offline_screens_test.dart` (the screens).

Decisions the owner may change: the kept money is 60 days and only the all-money tab keeps it (a project's money page
does not); an untick only takes back a tick made offline (the kept list holds open tasks only, so there is no done
task to reopen); expenses added offline can't be edited or deleted offline (they show as their raw line until they
sync); an offline expense line names its project by `/Name` exactly as online, and a name it can't find stays in the
note under General rather than asking.
