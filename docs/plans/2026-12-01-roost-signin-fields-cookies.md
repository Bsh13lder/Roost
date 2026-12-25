# Sign-in fields, cookie notices and redrawn pages (owner, 2026-12-01)

Why: Gela's Wizz Air check-in took about 5 minutes and ended on a Sign-in card that asked only for a password, though
Gela did not know the owner's email. Grok reached the same pop-up in 1–2 minutes. Both lost time to the cookie
notice, and Gela lost two more model turns to clicks refused because the page redrew itself between look and click.
The owner: "it should show the fields the sign-in shows", "I don't mind speed if the steps are accurate", and "it
should be generically good", not a Wizz Air fix. Roost Lead (the owner's Grok bot) described what the owner sees in
Grok: an in-chat form with the fields the sign-in needs, the bot never sees them, and cookie notices are closed by
the bot itself.

## F1. The Sign-in card shows the form's name box

- A password card (`secret_field = "password"`) whose page has exactly one email or user-name sign-in box
  (`PageTarget.sign_in_box`, never a secret, card or other site's box) also carries `name_field`: `email` (the box is
  `type=email` or its label says email, e-mail or correo, `NAME_FIELD_EMAIL_WORDS`) or `username`. Two such boxes:
  none (Roost never guesses which). A code card never has one. Set by `field_upgrade` and `ask_secret_field`
  (`roost/signin/secret_tool.py: name_kind`).
- Schema v53 `stuck_cards.name_field` (a fixed word, plaintext). `StuckCardOut`, the `stuck` message body and the
  card line ("Type your wizzair.com email and password here") carry it.
- `POST /api/stuck/{id}/secret` takes `name` (optional, ≤ `VAULT_USERNAME_MAX_CHARS`). A name sent to a card with no
  name box is 400; a page whose name box is gone is 409 and nothing is typed. The name goes into the page's own box
  first (clicked, focus checked, selected, typed, read back), then the password. Save in Vault keeps the two
  together. Neither is logged, stored outside Vault, put in a message, an event or a prompt; the audit keeps
  `length` and `name_length`.
- Web (`SecretField.tsx`) and phone (`secret_field.dart`): an Email or User name box above the password, emptied with
  it on Send.

## F2. Cookie notices closed by Roost before a look

`roost/computer_use/consent_close.py`: before every `look`, the button inside a cookie or consent notice that
declines or closes it (the buttons `commit_class` already calls browsing: Reject, then Only necessary, then Close or
Dismiss) is clicked once per site per run, never Accept, never while the owner holds the computer, never in another
site's frame. The look carries "Roost closed a cookie notice for you by clicking …". A notice with only Accept stays
for the bot.

## F3. A redrawn control is found again

`roost/computer_use/aim.py: twin`: when a look's numbered node is gone on the same address, the one live control that
matches it in everything the gate reads but its node is the control. None, several, a changed control or another
address still refuse with "Look again".

Not done (owner chose accuracy over speed): a faster model for steps, several actions per model call.

## Later the same night (owner: "fix all you need, make it smooth like Grok: routines, cards, everything")

- F4. A sign-in card types into its own site's tab: answering it, or Take control, first brings the bot's tab on the
  card's site to the front (`roost/desk/tabs.py: bring_up_site_tab`); Take control never loads the card's page over
  another tab. A routine had brought WhatsApp up over the waiting Wizz Air card.
- F5. A page watch check puts back the tab that was in front before it (`front_tab_id`, `put_back_tab` in
  `roost/routines/watch.py`), so a check every five minutes no longer moves the computer under you or the bot.
- F6. A refused stale number (`[n]` no longer names its control) comes back with a fresh text glance, counted as a
  look, so the next step acts on a current view without a look of its own (`ComputerUse._refused_with_glance`).
- F7. A routine run sees its own last real report (the newest run-log reply that was not "[nothing new]", clipped to
  `ROUTINE_LAST_REPORT_MAX_CHARS`, escaped in `<last_report>`) with the rule to reply [nothing new] when nothing that
  matters changed (`roost/routines/last_report.py`). A report from a tainted run is shown only to a routine whose
  runs start tainted, so no run becomes tainted by it.
- F8. A model step or tool call slower than `SLOW_STEP_WARN_S` (30 s) logs one warning with its name and seconds,
  never content (`roost/talk/steps.py`), to find where a slow run spends its time.

## The next morning (owner, 2026-12-02: "why is it still struggling?")

- F9. A page watch check never loads its page over the bot's tab: with no tab already showing its site's front page
  (and a bot tab that isn't blank), the check reads in a new tab (`Desk.new_tab`, `roost/desk/tabs.py: watch_tab`),
  kept for a front page so the next check reuses it, closed after a deeper address. Gela's WhatsApp check had loaded
  WhatsApp into the only tab, over the Wizz Air sign-in page its card waited on.
- F10. Answering a sign-in card, or Take control, when no tab shows the card's site opens the card's own page in a new
  tab (`open_in_new_tab`; an answer waits up to `SIGN_IN_REOPEN_READY_S` for it to settle), never over the tab in front.
- F11. The phone shows the server's reason for a refused card answer (a 409 with a `detail`), and "Already answered."
  only when there is none; it had said "Already answered." on a card that was still open.
- Found, not fixed: the slow steps were the page, not the model. Wizz Air's tab kept its main thread at ~95% of a
  core, and every look and click waits behind it (a click 137 s, a look 57 s, `request_sign_in` 85 s, F8's log).

## The same evening (owner, 2026-12-02: "I can't take control of the bot, and it took 6 minutes just to click Sign in")

Measured live on Gela's computer with the Wizz Air sign-in dialog open:

- **F12. A frozen background tab cost 30 s per check.** Chrome froze the background WhatsApp tab, which then never
  answered a page call. `front_tab` asked every tab one after another, each with `CDP_SEND_TIMEOUT_S` (30 s), so
  `current_url`, a first `tabs()` and every new session each waited 30 s. Take control starts with `current_url`, the
  phone gives up after 30 s, and so control was never taken. Now every tab is asked at once and gets
  `FRONT_TAB_PROBE_S` (3 s); one that doesn't answer counts as hidden (a frozen tab is never the one in front).
  Live: `current_url` went from 30.5 s to 3 s.
- **F13. A look's box calls went out one by one.** Wizz's dialog has a full-screen `backdrop-filter: blur(3px)` over
  an endless loading spinner; with no GPU each frame re-blurs the screen in software, the page's main thread is about
  95% busy, and each of a look's ~190 `DOM.getBoxModel` calls waited for a frame (27 s). The calls now go out
  together (`page_targets._targets`, `ready.busy_marks`), and while Roost reads the page its animations stand still
  (`_animations_paused`: `Animation.setPlaybackRate` 0, then 1 again; Chrome resets it on detach, checked live, so
  a dropped connection never leaves a site frozen). Live: reading the controls went from about 30 s to 0.4 s.
- **F14. The phone waits longer for a card's computer steps.** Take control, Check again and the masked field work
  on the bot's computer; the phone now gives them `stuckCardReceiveTimeout` (90 s) instead of 30 s.

## Later that evening (owner, 2026-12-02: "he missed the password field, Brave needs an update, the live screen goes black")

- **F15. A refused Vault fill now says why in the log.** `use_vault_password` refused Gela's saved Wizz Air login
  and nothing recorded which check stopped it; every refusal now logs Roost's own fixed reason (never the login).
- **F16. The computer gets 3 CPUs, not 1.5** (`COMPUTER_CPUS`; Docker has 8 and at most 3 computers run). With 1.5,
  Brave drawing Wizz Air's blur starved the screen server.
- **F17. The phone waits 20 s, not 6 s, for a live screen's first picture** (`livePictureWait`). On the busy
  computer every try was dropped at 6 s, so the screen stayed black.
- Brave in the computer image went from 1.98.60 to 1.100.62 (`make computer-image`; a computer is made again from
  the new image when its container is removed; its profile volume, and so its sign-ins, stay).
- Not a Roost fault: the computer restart at 19:05 came from diagnostics run beside the gateway. The keeper's relay
  lets one CDP connection live per bot, so a second one cut the gateway's, and two cut calls in 20 minutes read as a
  hung browser. Never probe a bot's browser while Roost uses it.

## Keep me signed in (owner, 2026-12-03: "if Gela sees keep me signed in somewhere, ask me, or show a checkbox in the card when I add the ID and password")

- **F18, the card asks.** A password card (web and phone 1.0.72) has **Keep me signed in** under Save in Vault, on by
  default; a code card has neither. `POST /api/stuck/{id}/secret` takes `keep` (true · false · absent). After the
  name and password are typed, Roost ticks or unticks the sign-in form's own box to match (`roost/signin/keep_box.py`:
  the page's one checkbox whose words say keep me signed in, stay logged in, remember me, mantener la sesión or
  recordarme; never one in another site's frame; none or two are left alone; read back after the click, which never
  sends the form). The continue line says what happened ("… and ticked Keep me signed in. Carry on."), and the audit
  keeps `keep` and `keep_box`. A box that won't play never undoes the typing.
- **F19, a Vault fill keeps you signed in.** `use_vault_password` ticks the same box after the password (a saved login
  is one you want to stay signed in with), and its result says so; the bot still clicks Sign in itself.
- `Page.box_checked` reads a checkbox's state in the `roost-box` isolated world (an `<input>`, `aria-checked`, or the
  one checkbox inside a label).
- **F20, an error reply is an answer** (2026-12-03, Gela's logs): Brave 1.100 answers `Storage.clearDataForOrigin`
  with `storageTypes: "all"` by "Internal error". The pending "this time only" Wizz Air clear of 2026-12-02 then
  failed after every run (each try deleted the site's cookies first, so Gela was signed out again and again), and
  each failure counted toward `DESK_UNANSWERED_STREAK`, which restarted the computer at 13:26 and 13:58. Now
  `CdpErrorReply` (the browser replied with an error) never counts toward a hung browser (timeouts still do), and
  `clear_site` asks `SITE_CLEAR_FALLBACK_TYPES` when "all" is refused, and skips (logs) an origin the browser
  won't clear: the cookies are already gone, so the sign-out completes once and is forgotten.
